# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

import aws_cdk as cdk
from aws_cdk import (
    Stack,
    Stage,
    pipelines,
    aws_codecommit as codecommit,
    aws_codepipeline_actions as codepipeline_actions,
    aws_iam as iam
)
from constructs import Construct

from lib.serverless_api_stack import ServerlessApiStack
from lib.cognito_stack import CognitoStack


class AppStage(Stage):
    def __init__(self, scope: Construct, id: str, cognito_stack_name="", **kwargs):
        super().__init__(scope, id, **kwargs)
        self.cognito_stack_name = cognito_stack_name
        cognito_stack = CognitoStack(self, cognito_stack_name)
        # CDK pipeline prefixed Cognito stack name with Pipeline name automatically, need to address it while passing name to the API stack
        api_stack = ServerlessApiStack(self, "Api", cognito_stack_name=id+"-"+cognito_stack_name)
        api_stack.add_dependency(cognito_stack)
        self.api_stack_name = cdk.CfnOutput(api_stack, 'stack_name', value=api_stack.stack_name)


class ApiPipelineStack(Stack):

    def __init__(self, scope: Construct, id: str, **kwargs) -> None:
        super().__init__(scope, id, **kwargs)

        CODECOMMIT_REPO_NAME = cdk.CfnParameter(self, "CodeCommitRepoName",
                                                type="String",
                                                default="serverless-api-pipeline-cdk",
                                                description="CodeCommit repository with the project code").value_as_string

        PIPELINE_NAME = "serverless-api-pipeline-cdk"

        repository = codecommit.Repository(self, 'ServerlessApiRepository',
                                           repository_name=CODECOMMIT_REPO_NAME)
        source = pipelines.CodePipelineSource.code_commit(repository, 'main',
                                                          trigger=codepipeline_actions.CodeCommitTrigger.POLL)

        pipeline = pipelines.CodePipeline(self, "Pipeline",
                                          pipeline_name=PIPELINE_NAME,
                                          docker_enabled_for_synth=True,
                                          synth=pipelines.CodeBuildStep(
                                              "Synth",
                                              input=source,
                                              commands=[
                                                  'cd ./serverless-rest-api/python-http-cdk',
                                                  'npm install -g aws-cdk',
                                                  'pip install -r requirements.txt',
                                                  'pip install -r ./src/api/requirements.txt',
                                                  'cdk synth --output $CODEBUILD_SRC_DIR/cdk.out'
                                              ]
                                          )
                                          )

        # Add testing stage to the pipeline and testing activity with permissions necessary to run integration tests
        testing_stage = AppStage(self, 'serverless-api-pipeline-cdk-Testing', cognito_stack_name='Cognito')
        testing_action = pipelines.CodeBuildStep(
            'IntegrationTest',
            input=source,
            commands=[
                'cd ./serverless-rest-api/python-http-cdk',
                'pip install -r ./tests/requirements.txt',
                'pip install -r ./src/api/requirements.txt',
                'python -m pytest tests/integration -v'
            ],
            env_from_cfn_outputs={
                'TEST_APPLICATION_STACK_NAME': testing_stage.api_stack_name
            },
            role_policy_statements=[
                iam.PolicyStatement(
                    effect=iam.Effect.ALLOW,
                    actions=[
                        'cognito-idp:AdminDeleteUser',
                        'cognito-idp:AdminConfirmSignUp',
                        'cognito-idp:AdminAddUserToGroup'
                    ],
                    resources=[f'arn:aws:cognito-idp:{cdk.Aws.REGION}:{cdk.Aws.ACCOUNT_ID}:userpool/*'],
                ),
                iam.PolicyStatement(
                    effect=iam.Effect.ALLOW,
                    actions=['secretsmanager:GetRandomPassword'],
                    resources=['*'],
                ),
                iam.PolicyStatement(
                    effect=iam.Effect.ALLOW,
                    actions=['dynamodb:*'],
                    resources=[f'arn:aws:dynamodb:{cdk.Aws.REGION}:{cdk.Aws.ACCOUNT_ID}:table/{testing_stage.stage_name}*'],
                ),
                iam.PolicyStatement(
                    effect=iam.Effect.ALLOW,
                    actions=['cloudformation:DescribeStacks'],
                    resources=[
                        f'arn:aws:cloudformation:{cdk.Aws.REGION}:{cdk.Aws.ACCOUNT_ID}:stack/{testing_stage.stage_name}*/*',
                        f'arn:aws:cloudformation:{cdk.Aws.REGION}:{cdk.Aws.ACCOUNT_ID}:stack/{testing_stage.cognito_stack_name}/*'
                    ],
                ),
            ]
        )
        pipeline.add_stage(testing_stage, post=[testing_action])

        # Create production deployment stage to the pipeline with manual approval action
        deployment_stage = AppStage(self, 'serverless-api-pipeline-cdk-Deployment', cognito_stack_name='Cognito')
        pipeline.add_stage(deployment_stage,
                           pre=[pipelines.ManualApprovalStep('ApproveProductionDeployment')]
                           )
