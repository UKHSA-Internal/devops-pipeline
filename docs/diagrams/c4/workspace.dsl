workspace "UKHSA DevOps Pipeline" "The C4 model for the pipeline standard." {

    !identifiers hierarchical

    model {
        serviceEngineer = person "Service Engineer" "A developer on a service team."
        productionApprover = person "Production Approver" "Approves a release into production."
        governance = person "Governance" "Reads the view across services."

        service = softwareSystem "The Service" "Built and deployed into each environment." "Outside" {
            callerWorkflow = container "Caller Workflow" "Runs on a pull request and on merge to main. Names the major version it runs." "GitHub Actions workflow"
            settingsFile = container "Settings File" "Environments, test suites, approvers, health endpoint. Copied from the starting template once, then owned by the team." "YAML file"
        }

        pipeline = softwareSystem "The DevOps Pipeline" "One pipeline that every service calls. It runs the same steps in the same order and writes a run record for every change." {

            sharedPipelineWorkflow = container "Shared Pipeline Workflow" "Runs the steps in a fixed order and stops the run if one fails. Held in .github/workflows/." "GitHub Actions reusable workflow" {
                resolveDeployments = component "Resolve Deployments" "Reads the settings file once and works out what the rest of the run needs: which environments to deploy to, the test suites and the health endpoint."
                check = component "Check" "Settings and formatting."
                test = component "Test" "Each declared suite, its own job, in parallel."
                scan = component "Scan" "Code and secrets."
                build = component "Build" "Packaged once, used in every environment."
                deploy = component "Deploy" "Assumes a role in the target account."
                verify = component "Verify" "Calls the health endpoint."
                approvalGuard = component "Approval Guard" "Holds the run before Production. Waits for the approvers the service declares, or a recorded exception. Whoever started the run cannot be the one to approve it."
                publishRunReport = component "Publish Run Report" "Writes the run record and the summary a reviewer reads. Runs even if a step above it failed."
            }

            stepActions = container "Step Actions" "What each step does. Held in packages/shared-workflows/." "Composite actions"
            settingsChecker = container "Settings Checker" "Reads a service's settings file and reports gaps. Errors fail the step. Held in packages/settings-checker/." "Python"
            startingTemplate = container "Starting Template" "What a new service copies to get started. Held in packages/app-template/."
            oneRelease = container "One Release" "Everything in the repository, under one version. Cutting a release tags the commit and moves the major alias to it." "Git tag and major alias"
        }

        github = softwareSystem "GitHub" "Holds the code and runs the pipeline." "Outside"
        scanningTools = softwareSystem "Scanning Tools" "Check the code and the commits for secrets." "Outside"
        serviceEnvironments = softwareSystem "Service Environments" "Development, Pre-production and Production." "Outside"
        runRecord = softwareSystem "Run Record" "What ran, what was checked and what was deployed." "Outside"
        settingsCheckerReport = softwareSystem "Settings Checker Report" "The view across services that governance reads." "Outside"

        # Level 1
        serviceEngineer -> pipeline "Raises a change"
        pipeline -> serviceEngineer "Returns a run record"
        pipeline -> productionApprover "Asks for approval"
        pipeline -> governance "What was checked"
        pipeline -> github "Reads the code"
        pipeline -> scanningTools "Sends code to check"
        pipeline -> service "Deploys and verifies"

        # Level 2
        service.callerWorkflow -> pipeline.sharedPipelineWorkflow "Calls the pipeline"
        service.settingsFile -> pipeline.sharedPipelineWorkflow "Read on every run"
        pipeline.sharedPipelineWorkflow -> pipeline.stepActions "Runs each step in order"
        pipeline.sharedPipelineWorkflow -> runRecord "One record per run"
        pipeline.stepActions -> serviceEnvironments "Deploys, then verifies"
        service.settingsFile -> pipeline.settingsChecker "Read on a schedule"
        pipeline.settingsChecker -> settingsCheckerReport "Across every service"
        pipeline.startingTemplate -> service.settingsFile "Copied once, to start a service off"

        # Level 2, the repository
        pipeline.sharedPipelineWorkflow -> pipeline.oneRelease "Released together"
        pipeline.stepActions -> pipeline.oneRelease "Released together"
        pipeline.settingsChecker -> pipeline.oneRelease "Released together"
        pipeline.startingTemplate -> pipeline.oneRelease "Released together"
        pipeline.oneRelease -> service.callerWorkflow "A service names the major version"
        pipeline.oneRelease -> service.settingsFile "Shipped by the template"

        # Level 3
        service.settingsFile -> pipeline.sharedPipelineWorkflow.resolveDeployments "Read once at the start"
        pipeline.sharedPipelineWorkflow.resolveDeployments -> pipeline.sharedPipelineWorkflow.check "Passed to each step"
        pipeline.sharedPipelineWorkflow.check -> pipeline.sharedPipelineWorkflow.test "Then"
        pipeline.sharedPipelineWorkflow.test -> pipeline.sharedPipelineWorkflow.scan "Then"
        pipeline.sharedPipelineWorkflow.scan -> pipeline.sharedPipelineWorkflow.build "Then"
        pipeline.sharedPipelineWorkflow.build -> pipeline.sharedPipelineWorkflow.deploy "Then"
        pipeline.sharedPipelineWorkflow.deploy -> pipeline.sharedPipelineWorkflow.verify "Then"
        pipeline.sharedPipelineWorkflow.check -> pipeline.settingsChecker "Runs it"
        pipeline.sharedPipelineWorkflow.approvalGuard -> pipeline.sharedPipelineWorkflow.deploy "Before Production only"
        pipeline.sharedPipelineWorkflow.deploy -> serviceEnvironments "Once per environment, in order"
        pipeline.sharedPipelineWorkflow.publishRunReport -> runRecord "One per run"
    }

    views {
        properties {
            # No last modified date or version on the picture. Git holds both, and a
            # stamped date changes the exported file on every rebuild.
            "structurizr.metadata" "false"
        }

        systemContext pipeline "1-context" "Who uses the pipeline, what it connects to and what it produces." {
            include *
            exclude runRecord serviceEnvironments settingsCheckerReport
            autoLayout lr
            title "System Context Diagram: The DevOps Pipeline"
        }

        container pipeline "2-pipeline-overview" "The pieces that make up the standard and how a service connects to them." {
            include service.callerWorkflow service.settingsFile
            include pipeline.sharedPipelineWorkflow pipeline.stepActions pipeline.settingsChecker pipeline.startingTemplate
            include runRecord serviceEnvironments settingsCheckerReport
            autoLayout lr
            title "Container Diagram: The DevOps Pipeline"
        }

        component pipeline.sharedPipelineWorkflow "3-pipeline-components" "What runs on every change and in what order. A failed step stops the run. Deploy and Verify run once per environment: Development first, then Pre-production, then Production." {
            include *
            include service.settingsFile pipeline.settingsChecker
            include serviceEnvironments runRecord
            autoLayout lr
            title "Component Diagram: The Shared Pipeline Workflow"
        }

        container pipeline "7-where-the-code-lives" "One repository, what sits in it, and how a service picks it up. Everything in it releases together under one version, which removes the question of which combination a service has." {
            include pipeline.sharedPipelineWorkflow pipeline.stepActions pipeline.settingsChecker pipeline.startingTemplate pipeline.oneRelease
            include service.callerWorkflow service.settingsFile
            autoLayout lr
            title "Container Diagram: The Pipeline Repository"
        }

        styles {
            element "Element" {
                shape RoundedBox
                background #FFFFFF
                stroke #1F4E5F
                strokeWidth 4
                color #1A2733
                fontSize 22
            }
            element "Person" {
                shape Person
                background #FFFFFF
                stroke #4A6FA5
                strokeWidth 4
                color #1A2733
            }
            element "Outside" {
                background #E6EBEE
                stroke #6B7480
                strokeWidth 3
                color #1A2733
            }
            relationship "Relationship" {
                thickness 2
                color #4A5560
                style solid
                routing Orthogonal
                fontSize 20
            }
        }
    }
}
