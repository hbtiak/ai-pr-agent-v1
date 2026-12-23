pipeline {
    agent {
        //label 'heijar-1 || power'/
        label 'power'        
    }

    tools {
        jdk 'sapmachine-jdk-21'
        nodejs 'nodejs-22.22.1'
    }

    options {
        disableConcurrentBuilds()
        buildDiscarder(logRotator(numToKeepStr: '20', artifactNumToKeepStr: '5'))
        timeout(time: 90, unit: 'MINUTES')
        timestamps()
    }

    environment {
        NPM_CONFIG_REGISTRY = 'https://artifactory.dormakaba.net/artifactory/api/npm/git-wad-vanguard-npm-virtual/'
        MAVEN_REPOSITORY_URL = 'https://artifactory.dormakaba.net/artifactory/gitwad-trinity-cloud-maven-remote'
		AI_AGENT_URL = "http://10.242.36.41:8000"

    }

    stages {
		        stage('detect changes') {
            steps {
                script {
                    env.IS_PR_BUILD = (env.CHANGE_ID ? 'true' : 'false')
                    env.HAS_HYBRIS = 'true'
                    env.HAS_ANGULAR = 'true'
                    env.HAS_SONAR_FILES = 'true'
                    env.IMPACTED_JAVA_TESTS = ''
                    env.IMPACTED_ANGULAR_SPECS = ''
                    env.SONAR_CHANGED_FILES = ''

                    if (env.IS_PR_BUILD == 'true') {
                        sshagent (credentials: ['jenkins-bitbucket-ssh-private-key']) {
                            sh "git config --global --add safe.directory '*'"
                            def baseRef = env.CHANGE_TARGET ?: 'develop'
                            sh "git fetch --quiet --no-tags --depth=1 origin ${baseRef} || true"

                            def allChanged = sh(
                                returnStdout: true,
                                script: "git --no-pager diff origin/${baseRef}...HEAD --name-only || true"
                            ).trim()

                            def changedList = allChanged ? allChanged.split('\n').findAll { it.trim() } : []

                            env.HAS_HYBRIS = changedList.any { it.startsWith('core-customize/') }.toString()
                            env.HAS_ANGULAR = changedList.any { it.startsWith('js-storefront/') }.toString()

                            env.IMPACTED_JAVA_TESTS = sh(
                                returnStdout: true,
                                script: """
                                    git --no-pager diff origin/${baseRef}...HEAD --name-only --diff-filter=AM \\
                                      | grep '^core-customize/.*\\.java\$' \\
                                      | grep -v 'hybrisgen' \\
                                      | while IFS= read -r f; do
                                          name=\$(basename "\$f" .java | sed 's/Test\$//')
                                          echo "com.dormakaba.*\${name}*"
                                        done \\
                                      | sort -u | paste -sd, - || true
                                """
                            ).trim()

                            env.IMPACTED_ANGULAR_SPECS = sh(
                                returnStdout: true,
                                script: """
                                    git --no-pager diff origin/${baseRef}...HEAD --name-only --diff-filter=AM \\
                                      | grep -E '^js-storefront/dormakabastore/src/app/.*\\.(component|service|pipe|directive|spec)\\.ts\$' \\
                                      | sed -E 's|^js-storefront/dormakabastore/||; s|\\.spec\\.ts\$|.ts|; s|\\.ts\$|.spec.ts|' \\
                                      | sort -u | paste -sd, - || true
                                """
                            ).trim()

                            env.SONAR_CHANGED_FILES = sh(
                                returnStdout: true,
                                script: """
                                    git --no-pager diff origin/${baseRef}...HEAD --name-only --diff-filter=AM \\
                                      | grep -E '^core-customize/.*\\.(java|xml)\$' \\
                                      | grep -v 'hybrisgen' \\
                                      | sed 's|^core-customize/||' \\
                                      | paste -sd, - || true
                                """
                            ).trim()
                            env.HAS_SONAR_FILES = (env.SONAR_CHANGED_FILES ? 'true' : 'false')

                            if (env.AI_AGENT_URL && env.HAS_HYBRIS == 'true' && env.IMPACTED_JAVA_TESTS) {
                                echo "INFO - Querying external AI PR Agent for transitive Java test impact..."
                                def aiExpandedTests = sh(
                                    returnStdout: true,
                                    script: """
                                        curl -s -m 10 -X POST "${env.AI_AGENT_URL}/api/v1/impact-analysis" \\
                                          -H "Content-Type: application/json" \\
                                          -d '{"pr_id":"${env.CHANGE_ID}","base":"${baseRef}","initial_tests":"${env.IMPACTED_JAVA_TESTS}"}' \\
                                          | grep -oP '"expanded_tests":\\s*"\\K[^"]+' || echo ""
                                    """
                                ).trim()
                                if (aiExpandedTests) {
                                    env.IMPACTED_JAVA_TESTS = aiExpandedTests
                                }
                            }
                        }
                    }

                    echo "BUILD SCOPE -> PR:${env.IS_PR_BUILD} | Hybris:${env.HAS_HYBRIS} | JavaTests:${env.IMPACTED_JAVA_TESTS} | Angular:${env.HAS_ANGULAR} | Specs:${env.IMPACTED_ANGULAR_SPECS} | Sonar:${env.HAS_SONAR_FILES}"
                }
            }
        }

        // The hybris and angular tracks run one after the other, not in parallel:
        // together they used up the 16 GiB "power" agent and froze it (DEVOPSDESK-7647).
        stage('hybris track') {
			when {
                expression { return env.HAS_HYBRIS == 'true' }
            }
            stages {

                stage('setup hybris') {
                    options {
                        timeout(time: 20, unit: 'MINUTES')
                        retry(3)
                    }
                    steps {
                        script {
                            echo "Environment: "
                            sh 'printenv'
                            echo "INFO - setup hybris"
                            dir('core-customize') {
                                sh './gradlew setupLocalDevelopment'
                            }
                        }
                    }
                }

                stage('configure hybris') {
                    steps {
                        script {
                            echo "INFO - configure hybris properties"
                            dir('core-customize/hybris/config') {
                                sh '''
                                    echo "Concatenating properties files from local-config into local.properties"

                                    # Remove existing local.properties if it exists
                                    rm -f local.properties

                                    # Create new local.properties with all files from local-config
                                    # Sort files numerically to ensure correct order (10, 20, 50, 99)
                                    for file in $(ls local-config/*.properties | sort -V); do
                                        echo "Adding $file to local.properties"
                                        echo "" >> local.properties
                                        echo "# From $file" >> local.properties
                                        cat "$file" >> local.properties
                                    done

                                    echo "local.properties created successfully"

                                    # Add additional properties for Jenkins build
                                    echo "" >> local.properties
                                    echo "# Additional properties for Jenkins build" >> local.properties
                                    echo "installed.tenants=junit" >> local.properties
                                    echo "solrserver=true" >> local.properties
                                    echo "spring.profiles.active=mock,fakeService" >> local.properties

                                    echo "Added junit tenant and test configuration"
                                '''
                            }
                        }
                    }
                }

                stage('build hybris') {
                    options {
                        timeout(time: 60, unit: 'MINUTES')
                        retry(2)
                    }
                    steps {
                        script {
                            // Gradle/ant calls npm and Maven internally, so write auth config files using
                            // devops-technical-user instead of relying on global Jenkins agent state.
                            withCredentials([usernamePassword(
                                credentialsId: 'devops-technical-user',
                                usernameVariable: 'ARTIFACTORY_USER',
                                passwordVariable: 'ARTIFACTORY_PASSWORD'
                            )]) {
                                sh '''
                                    set +x
                                    NPM_AUTH=$(echo -n "${ARTIFACTORY_USER}:${ARTIFACTORY_PASSWORD}" | base64 -w 0)
                                    cat > "${WORKSPACE}/.npmrc-auth-hybris" << NPMRC
//artifactory.dormakaba.net/artifactory/api/npm/git-wad-vanguard-npm-virtual/:_auth=${NPM_AUTH}
//artifactory.dormakaba.net/artifactory/api/npm/git-wad-vanguard-npm-virtual/:always-auth=true
NPMRC

                                    HYBRIS_MAVEN_CONFIG="${WORKSPACE}/core-customize/hybris/bin/platform/resources/ant/maven-config"
                                    JAVA_USER_HOME=$(java -XshowSettings:properties -version 2>&1 | awk -F'= ' '/user.home =/ { print $2; exit }')
                                    if [ -z "${JAVA_USER_HOME}" ]; then
                                        echo "Could not determine Java user.home for Maven Ant settings" >&2
                                        exit 1
                                    fi
                                    echo "Installing Maven Artifactory settings for workspace and Java user.home=${JAVA_USER_HOME}"

                                    mkdir -p "${WORKSPACE}/.m2" "${WORKSPACE}/.ant" "${HYBRIS_MAVEN_CONFIG}" "${JAVA_USER_HOME}/.m2" "${JAVA_USER_HOME}/.ant"
                                    cp "${WORKSPACE}/core-customize/jenkins/maven-artifactory-settings.xml" "${WORKSPACE}/.m2/settings.xml"
                                    cp "${WORKSPACE}/core-customize/jenkins/maven-artifactory-settings.xml" "${HYBRIS_MAVEN_CONFIG}/settings.xml"
                                    cp "${WORKSPACE}/core-customize/jenkins/maven-artifactory-settings.xml" "${JAVA_USER_HOME}/.m2/settings.xml"
                                    ln -sfn "${WORKSPACE}/.m2/settings.xml" "${WORKSPACE}/.ant/settings.xml"
                                    ln -sfn "${JAVA_USER_HOME}/.m2/settings.xml" "${JAVA_USER_HOME}/.ant/settings.xml"

                                    chmod 600 "${WORKSPACE}/.npmrc-auth-hybris" "${WORKSPACE}/.m2/settings.xml" "${WORKSPACE}/.ant/settings.xml" "${HYBRIS_MAVEN_CONFIG}/settings.xml" "${JAVA_USER_HOME}/.m2/settings.xml" "${JAVA_USER_HOME}/.ant/settings.xml"
                                '''
                                echo "INFO - build hybris"
                                withEnv([
                                    "NPM_CONFIG_USERCONFIG=${WORKSPACE}/.npmrc-auth-hybris",
                                    "GRADLE_USER_HOME=${env.HOME}/.gradle",
                                    "GRADLE_OPTS=-Duser.home=${WORKSPACE}",
                                    "ANT_OPTS=-Duser.home=${WORKSPACE}",
                                    "JAVA_OPTS=-Duser.home=${WORKSPACE}",
                                    "MAVEN_OPTS=-Duser.home=${WORKSPACE}",
                                    "MAVEN_CONFIG=--settings ${WORKSPACE}/.m2/settings.xml"
                                ]) {
                                    dir('core-customize') {
                                        // 6g heap: the "power" agent has 16 GiB and no swap (DEVOPSDESK-7647: 16 GiB heap froze the agent).
                                        sh './gradlew -Duser.home="${WORKSPACE}" -Dorg.gradle.jvmargs="-Xmx6g -Duser.home=${WORKSPACE}" yall'
                                    }
                                }
                            }
                        }
                    }
                }

                stage('unittests') {
                    options {
                        timeout(time: 30, unit: 'MINUTES')
                    }
                    steps {
                        script {
                            echo "INFO - run unittests with jacoco"
                            dir('core-customize') {
                                try {
                                    if (env.IS_PR_BUILD == 'true') {
                                        if (env.IMPACTED_JAVA_TESTS) {
                                            echo "INFO - Running targeted JUnits with JaCoCo for: ${env.IMPACTED_JAVA_TESTS}"
                                            sh "./gradlew yjacocotests -Dtestclasses.packages='${env.IMPACTED_JAVA_TESTS}'"
                                            echo "INFO - generating JaCoCo XML report for SonarQube"
                                            sh './gradlew yjacocoreport'
                                        } else {
                                            echo "INFO - PR has no modified Java classes (only ImpEx/XML/properties). Skipping JUnits."
                                        }
                                    } else {
                                        sh './gradlew yjacocotests'
                                        echo "INFO - generating JaCoCo XML report for SonarQube"
                                        sh './gradlew yjacocoreport'
                                    }
                                } catch (Exception e) {
                                    echo "yjacocotests failed with: ${e.message}"
                                    currentBuild.result = 'UNSTABLE'
                                } finally {
                                    // Collect test results - path is relative to core-customize directory
                                    junit testResults: 'hybris/log/junit/**/*.xml',
                                          allowEmptyResults: true,
                                          skipPublishingChecks: false,
                                          skipMarkingBuildUnstable: false
                                }
                            }
                        }
                    }
                }

                stage('mutationtests') {
                    options {
                        timeout(time: 45, unit: 'MINUTES')
                    }
                    steps {
                        script {
                            if (params.RUN_MUTATION_TESTS) {
                                def rawChanges = ''
                                sshagent (credentials: ['jenkins-bitbucket-ssh-private-key']) {
                                    rawChanges = sh(
                                        returnStdout: true,
                                        script: '''
                                            git --no-pager diff origin/$CHANGE_TARGET...HEAD --name-only --diff-filter=AM \
                                              | grep '\\.java$' \
                                              | grep -v 'Test\\.java$' \
                                              | grep -v 'hybrisgen' \
                                              | while IFS= read -r f; do
                                                  name=$(basename "$f" .java)
                                                  echo "*${name}*"
                                                done \
                                              | paste -sd, - || true
                                        '''
                                    ).trim()
                                }

                                def JAVA_CHANGES = ''
                                if (rawChanges) {
                                    JAVA_CHANGES = rawChanges.split(',').collect { 'com.dormakaba.' + it }.join(',')
                                }

                                echo "INFO - run mutationtests"
                                echo "changes: ${JAVA_CHANGES}"

                                if (JAVA_CHANGES) {
                                    withEnv(["JAVA_CHANGES=${JAVA_CHANGES}"]) {
                                        echo "Java changes for mutation testing: $JAVA_CHANGES"
                                        dir('core-customize/hybris/bin/platform') {
                                            sh '. ./setantenv.sh && ant pitunittests -Dtestclasses.packages="$JAVA_CHANGES"'
                                        }
                                    }

                                    def mutationStatePath = 'core-customize/hybris/log/pt/mutations.xml'
                                    if (fileExists(mutationStatePath)) {
                                        echo "INFO - show mutationtest report"
                                        // dirty fix for lineNumber 0, Line number must be strictly positive: 0
                                        sh "sed -i 's|<lineNumber>0<|<lineNumber>1<|g' ${WORKSPACE}/${mutationStatePath}"
                                        pitmutation killRatioMustImprove: false, minimumKillRatio: 80.0, mutationStatsFile: "**/${mutationStatePath}"
                                    } else {
                                        echo "INFO - no mutationtest report exists"
                                    }
                                }
                            }
                        }
                    }
                }

            }
        }

        stage('angular track') {
			when {
                expression { return env.HAS_ANGULAR == 'true' }
            }
            stages {

                stage('build dormakabastore') {
                    options {
                        timeout(time: 30, unit: 'MINUTES')
                        retry(2)
                    }
                    steps {
                        echo "INFO - build storefront with clean node modules"
                        script {
                            dir('js-storefront/dormakabastore') {
                                // Inject auth via NPM_CONFIG_USERCONFIG — same pattern as the hybris track.
                                // This avoids modifying the git-tracked .npmrc file entirely.
                                withCredentials([usernamePassword(
                                    credentialsId: 'devops-technical-user',
                                    usernameVariable: 'ARTIFACTORY_USER',
                                    passwordVariable: 'ARTIFACTORY_PASSWORD'
                                )]) {
                                    sh '''
                                        NPM_AUTH=$(echo -n "${ARTIFACTORY_USER}:${ARTIFACTORY_PASSWORD}" | base64 -w 0)
                                        cat > "${WORKSPACE}/.npmrc-auth-angular" << NPMRC
//artifactory.dormakaba.net/artifactory/api/npm/git-wad-vanguard-npm-virtual/:_auth=${NPM_AUTH}
//artifactory.dormakaba.net/artifactory/api/npm/git-wad-vanguard-npm-virtual/:always-auth=true
NPMRC

                                        if ! command -v yarn &> /dev/null; then
                                            NPM_CONFIG_USERCONFIG="${WORKSPACE}/.npmrc-auth-angular" npm install -g yarn@1.22.19
                                        fi

                                        # --frozen-lockfile prevents yarn.lock updates (deterministic builds)
                                        NPM_CONFIG_USERCONFIG="${WORKSPACE}/.npmrc-auth-angular" yarn install --frozen-lockfile --ignore-engines
                                    '''

                                    echo "INFO - running ESLint + Stylelint on changed files"
                                    // Fetch base branch ref with SSH credentials so git diff works on SSH-cloned repos
                                    sshagent (credentials: ['jenkins-bitbucket-ssh-private-key']) {
                                        sh '''
                                            # Ensure base branch ref exists for diff (PR builds vs branch builds)
                                            BASE_REF="${CHANGE_TARGET:-develop}"
                                            git fetch --quiet --no-tags --depth=1 origin "${BASE_REF}" || true
                                            BASE_BRANCH="origin/${BASE_REF}" NPM_CONFIG_USERCONFIG="${WORKSPACE}/.npmrc-auth-angular" yarn lint
                                        '''
                                    }

                                    sh 'NPM_CONFIG_USERCONFIG="${WORKSPACE}/.npmrc-auth-angular" yarn build'
                                }
                            }
                        }
                    }
                }

                stage('angular-unittests') {
                    options {
                        timeout(time: 25, unit: 'MINUTES')
                    }
                    agent {
                        docker {
                            image 'artifactory.dormakaba.net/git-wad-containers-docker-local/node:22-bookworm-chrome'
                            registryUrl 'https://artifactory.dormakaba.net'
                            registryCredentialsId 'devops-technical-user'
                            reuseNode true
                            // Memory limit so an out-of-memory error kills the container, not the agent (DEVOPSDESK-7647).
                            // Must stay above the Node heap of 6144 MB set below, plus headless Chrome.
                            args '-u root --memory=8g'
                        }
                    }
                    steps {
                        script {
                            echo "INFO - run Angular unit tests with coverage (Docker)"

                            // Increase Node.js heap for Karma + Istanbul coverage instrumentation
                            // Default ~2GB is insufficient for 2800+ tests with code coverage
                            withEnv(['NODE_OPTIONS=--max-old-space-size=6144']) {
                            dir('js-storefront/dormakabastore') {
                                // Get list of new/modified Angular files in this PR
                                def changedFiles = []
                                sshagent (credentials: ['jenkins-bitbucket-ssh-private-key']) {
                                    sh "git config --global --add safe.directory '*'"

                                    def changes = sh(
                                        returnStdout: true,
                                        script: '''
                                            git --no-pager diff origin/$CHANGE_TARGET...HEAD --name-only --diff-filter=AM | \
                                            grep -E "^js-storefront/dormakabastore/src/app/.*\\.component\\.ts$|^js-storefront/dormakabastore/src/app/.*\\.service\\.ts$|^js-storefront/dormakabastore/src/app/.*\\.pipe\\.ts$|^js-storefront/dormakabastore/src/app/.*\\.directive\\.ts$" | \
                                            grep -v "\\.spec\\.ts$" || true
                                        '''
                                    ).trim()
                                    if (changes) {
                                        changedFiles = changes.split('\n').findAll { it }
                                    }
                                }

                                echo "INFO - Found ${changedFiles.size()} new/modified Angular files to check"

                                // Check for missing test files
                                def missingTests = []
                                changedFiles.each { file ->
                                    def specFile = file.replace('.ts', '.spec.ts')
                                    // Strip prefix since we're already in js-storefront/dormakabastore directory
                                    def relativeSpecFile = specFile.replace('js-storefront/dormakabastore/', '')
                                    if (!fileExists(relativeSpecFile)) {
                                        missingTests.add(file)
                                    }
                                }

                                if (missingTests.size() > 0) {
                                    echo """
╔══════════════════════════════════════════════════════════════════════════════╗
║                                                                              ║
║    🏴‍☠️  YARRR! SHIVER ME TIMBERS! NO TESTS DETECTED, YE SCALLYWAG! 🏴‍☠️        ║
║                                                                              ║
╠══════════════════════════════════════════════════════════════════════════════╣
║                                                                              ║
║   Ahoy, ye bilge rat! Ye thought ye could sail these waters                  ║
║   without proper test coverage? CAPTAIN JENKINS SEES ALL!                    ║
║                                                                              ║
║   These files be missin' their .spec.ts mates, ye landlubber:                ║
║                                                                              ║
"""
                                    missingTests.each { file ->
                                        echo "║   ☠️  ${file}"
                                    }
                                    echo """║                                                                              ║
║   Ye shall walk the plank until ye write proper unit tests!                  ║
║                                                                              ║
║   ⚓ "Dead men tell no tales... and neither does untested code!" ⚓           ║
║                                                                              ║
║   Now swab the deck and write those tests, or ye be sleepin'                 ║
║   with Davy Jones tonight! ARRRRR! 🦜                                        ║
║                                                                              ║
╚══════════════════════════════════════════════════════════════════════════════╝
"""
                                    error("YARRR! ${missingTests.size()} file(s) be missin' tests! Walk the plank, ye scurvy dog!")
                                }

                                // Run tests with coverage
                                def testFailed = false
                                def shouldRunKarma = (env.IS_PR_BUILD != 'true') || (env.IMPACTED_ANGULAR_SPECS != '')

                                if (shouldRunKarma) {
                                    def includeFlag = (env.IS_PR_BUILD == 'true' && env.IMPACTED_ANGULAR_SPECS) ? "--include='${env.IMPACTED_ANGULAR_SPECS}'" : ""
                                    echo "INFO - Executing Karma with flags: ${includeFlag ?: 'FULL SUITE'}"

                                    timeout(time: 10, unit: 'MINUTES') {
                                        def exitCode = sh(
                                            returnStatus: true,
                                            script: """
                                                export CI=true
                                                export CHROME_BIN=/usr/bin/google-chrome
                                                npx ng test --no-watch --browsers=ChromeHeadlessCI --karma-config=karma.conf.cjs --code-coverage ${includeFlag}
                                            """
                                        )
                                        if (exitCode != 0) {
                                            testFailed = true
                                            error("Angular unit tests failed! Fix the failing tests before merging.")
                                        }
                                    }
                                } else {
                                    echo "INFO - PR only modified HTML/SCSS/Assets (no .ts logic changes). Skipping Karma browser execution."
                                }


                                // Check coverage for changed files (80% threshold)
                                def lowCoverageFiles = []
                                def fileCoverageData = []

                                if (changedFiles.size() > 0 && fileExists('coverage/dormakabastore/lcov.info')) {
                                    changedFiles.each { file ->
                                        // Extract file path relative to src/
                                        def relativePath = file.replace('js-storefront/dormakabastore/', '')
                                        def coverageCheck = sh(
                                            returnStdout: true,
                                            script: """
                                                # Parse lcov.info to get coverage for this file
                                                awk -v file="${relativePath}" '
                                                    /^SF:/ { current_file = \$0; sub(/^SF:/, "", current_file); in_file = (current_file ~ file) }
                                                    in_file && /^LF:/ { lines = \$0; sub(/^LF:/, "", lines) }
                                                    in_file && /^LH:/ { hits = \$0; sub(/^LH:/, "", hits); if (lines > 0) { pct = (hits / lines) * 100; printf "%.1f", pct } }
                                                    /^end_of_record/ { in_file = 0 }
                                                ' coverage/dormakabastore/lcov.info || echo "0"
                                            """
                                        ).trim()

                                        if (coverageCheck && coverageCheck != "") {
                                            try {
                                                def coverage = coverageCheck.toFloat()
                                                fileCoverageData.add([file: file, coverage: coverage])
                                                if (coverage < 80.0) {
                                                    lowCoverageFiles.add([file: file, coverage: coverage])
                                                }
                                            } catch (NumberFormatException e) {
                                                // Skip if coverage value is not a valid number
                                                echo "WARN - Could not parse coverage for ${file}: ${coverageCheck}"
                                                fileCoverageData.add([file: file, coverage: 0.0])
                                            }
                                        }
                                    }

                                    if (lowCoverageFiles.size() > 0) {
                                        echo """
╔══════════════════════════════════════════════════════════════════════════════╗
║                                                                              ║
║  🏴‍☠️⚓  BLIMEY! YER COVERAGE BE EMPTIER THAN DAVY JONES' HEART! ⚓🏴‍☠️          ║
║                                                                              ║
╠══════════════════════════════════════════════════════════════════════════════╣
║                                                                              ║
║   Avast, ye sea dog! The Captain demands 80% coverage or ye'll               ║
║   be keel-hauled faster than ye can say "Blackbeard's ghost!"                ║
║                                                                              ║
║   These files be havin' holes bigger than cannonball damage:                 ║
║                                                                              ║
"""
                                        lowCoverageFiles.each { item ->
                                            def filled = (item.coverage / 10).toInteger()
                                            def empty = 10 - filled
                                            def bar = "🟩" * filled + "🟥" * empty
                                            echo "║   ☠️  ${item.file}"
                                            echo "║      Booty: [${bar}] ${item.coverage}% (Need 80% to board!)"
                                        }
                                        echo """║                                                                              ║
║   Yer test coverage be more sparse than rum on a dry island!                 ║
║                                                                              ║
║   🦜 "Pieces of eight? NAY! Pieces of TESTS, ye barnacle!"                   ║
║                                                                              ║
║   The Pirate Code be clear: No ship sails without 80% coverage!              ║
║   Batten down the hatches and write more tests, or face the kraken!          ║
║                                                                              ║
║   ⚓ Cap'n Jenkins has spoken! ⚓                                             ║
║                                                                              ║
╚══════════════════════════════════════════════════════════════════════════════╝
"""
                                        error("ARRR! ${lowCoverageFiles.size()} file(s) be under 80% coverage! To Davy Jones' locker with ye!")
                                    }
                                }

                                // Collect test results
                                junit testResults: 'test-results/*.xml',
                                      allowEmptyResults: true,
                                      skipPublishingChecks: false,
                                      skipMarkingBuildUnstable: false

                                // Parse test results for summary report
                                def totalTests = 0
                                def passedTests = 0
                                def failedTests = 0
                                def testResultsXml = sh(
                                    returnStdout: true,
                                    script: '''
                                        if [ -f test-results/angular-tests.xml ]; then
                                            grep -oP 'tests="\\K[0-9]+' test-results/angular-tests.xml | head -1 || echo "0"
                                        else
                                            echo "0"
                                        fi
                                    '''
                                ).trim()
                                def failuresXml = sh(
                                    returnStdout: true,
                                    script: '''
                                        if [ -f test-results/angular-tests.xml ]; then
                                            grep -oP 'failures="\\K[0-9]+' test-results/angular-tests.xml | head -1 || echo "0"
                                        else
                                            echo "0"
                                        fi
                                    '''
                                ).trim()

                                try {
                                    totalTests = testResultsXml.toInteger()
                                    failedTests = failuresXml.toInteger()
                                    passedTests = totalTests - failedTests
                                } catch (Exception e) {
                                    echo "WARN - Could not parse test results XML"
                                }

                                // Parse total coverage from coverage-summary.json
                                def totalCoverage = "N/A"
                                def branchCoverage = "N/A"
                                def functionCoverage = "N/A"
                                def lineCoverage = "N/A"

                                if (fileExists('coverage/dormakabastore/coverage-summary.json')) {
                                    def coverageSummary = sh(
                                        returnStdout: true,
                                        script: '''
                                            cat coverage/dormakabastore/coverage-summary.json | grep -oP '"lines":\\s*\\{[^}]*"pct":\\s*\\K[0-9.]+' | head -1 || echo "0"
                                        '''
                                    ).trim()
                                    def branchSummary = sh(
                                        returnStdout: true,
                                        script: '''
                                            cat coverage/dormakabastore/coverage-summary.json | grep -oP '"branches":\\s*\\{[^}]*"pct":\\s*\\K[0-9.]+' | head -1 || echo "0"
                                        '''
                                    ).trim()
                                    def functionSummary = sh(
                                        returnStdout: true,
                                        script: '''
                                            cat coverage/dormakabastore/coverage-summary.json | grep -oP '"functions":\\s*\\{[^}]*"pct":\\s*\\K[0-9.]+' | head -1 || echo "0"
                                        '''
                                    ).trim()

                                    totalCoverage = coverageSummary ?: "N/A"
                                    branchCoverage = branchSummary ?: "N/A"
                                    functionCoverage = functionSummary ?: "N/A"
                                    lineCoverage = coverageSummary ?: "N/A"
                                }

                                // Calculate average coverage for changed files
                                def avgChangedCoverage = "N/A"
                                if (fileCoverageData.size() > 0) {
                                    def totalCov = 0.0
                                    fileCoverageData.each { totalCov += it.coverage }
                                    avgChangedCoverage = String.format("%.1f", totalCov / fileCoverageData.size())
                                }

                                // Generate comprehensive report
                                if (!testFailed) {
                                    echo """
╔══════════════════════════════════════════════════════════════════════════════╗
║                                                                              ║
║   🏴‍☠️ ⚓ ANGULAR UNIT TEST REPORT ⚓ 🏴‍☠️                                        ║
║                                                                              ║
╠══════════════════════════════════════════════════════════════════════════════╣
║                                                                              ║
║   📊 TEST RESULTS                                                            ║
║   ─────────────────────────────────────────────────────────────────────────  ║
║   Total Tests:     ${String.format("%-6s", totalTests)}                                                  ║
║   Passed:          ${String.format("%-6s", passedTests)} ✅                                               ║
║   Failed:          ${String.format("%-6s", failedTests)} ${failedTests > 0 ? '❌' : '✅'}                                               ║
║                                                                              ║
║   📁 CHANGED FILES ANALYZED                                                  ║
║   ─────────────────────────────────────────────────────────────────────────  ║
║   Files Checked:   ${String.format("%-6s", changedFiles.size())}                                                  ║
║   With Tests:      ${String.format("%-6s", changedFiles.size() - missingTests.size())} ✅                                               ║
║   Missing Tests:   ${String.format("%-6s", missingTests.size())} ${missingTests.size() > 0 ? '⚠️' : '✅'}                                               ║
║                                                                              ║
║   📈 COVERAGE SUMMARY                                                        ║
║   ─────────────────────────────────────────────────────────────────────────  ║
║   Total Line Coverage:      ${String.format("%-8s", lineCoverage + "%")}                                      ║
║   Total Branch Coverage:    ${String.format("%-8s", branchCoverage + "%")}                                      ║
║   Total Function Coverage:  ${String.format("%-8s", functionCoverage + "%")}                                      ║
║   Changed Files Avg:        ${String.format("%-8s", avgChangedCoverage + "%")} (min 80% required)                  ║
║                                                                              ║
"""
                                    if (fileCoverageData.size() > 0) {
                                        echo """║   📋 COVERAGE PER CHANGED FILE                                               ║
║   ─────────────────────────────────────────────────────────────────────────  ║"""
                                        fileCoverageData.each { item ->
                                            def fileName = item.file.replace('js-storefront/dormakabastore/src/app/', '')
                                            def cov = item.coverage
                                            def status = cov >= 80.0 ? '✅' : '❌'
                                            def filled = Math.min((cov / 10).toInteger(), 10)
                                            def empty = 10 - filled
                                            def bar = "█" * filled + "░" * empty
                                            echo "║   ${status} [${bar}] ${String.format("%5.1f", cov)}%  ${fileName.take(45)}"
                                        }
                                    }

                                    echo """║                                                                              ║
╠══════════════════════════════════════════════════════════════════════════════╣
║                                                                              ║
║   🎉 ALL CHECKS PASSED! Yer code be shipshape, ye worthy sea dog!            ║
║   Fair winds and following seas on yer voyage to production! 🦜              ║
║                                                                              ║
╚══════════════════════════════════════════════════════════════════════════════╝
"""
                                }
                            } // end dir('js-storefront/dormakabastore')
                            } // end withEnv NODE_OPTIONS
                        }
                    }
                    post {
                        always {
                            sh '''
                                set -eu
                                storefront="${WORKSPACE}/js-storefront/dormakabastore"
                                if [ -d "$storefront" ]; then
                                    chown -hR -- "$(stat -c '%u:%g' "$WORKSPACE")" "$storefront"
                                fi
                            '''
                        }
                    }
                }

            }
        }

        stage('sonarcheck') {
			when {
                expression { return env.HAS_HYBRIS == 'true' && env.HAS_SONAR_FILES == 'true' }
            }
            options {
                timeout(time: 15, unit: 'MINUTES')
                retry(2)
            }
            steps {
                script {
                   echo "INFO - run sonarcheck"
                   // SonarQube token from the Jenkins credential store (secret text
                   // 'sonarqube-token-devops-technical-user'), not from git. The SonarQube Ant task reads sonar.*
                   // from the platform configuration; the last occurrence of a key in local.properties wins, so this
                   // overrides any token from local-config. The workspace (core-customize/*) is removed in
                   // post { always }.
                   withCredentials([string(credentialsId: 'sonarqube-token-devops-technical-user', variable: 'SONAR_TOKEN')]) {
                        dir('core-customize') {
                           sh '''
                               printf '\\n# SonarQube token (Jenkins credential sonarqube-token-devops-technical-user)\\nsonar.login=%s\\n' "$SONAR_TOKEN" >> hybris/config/local.properties
                           '''

                           if (env.IS_PR_BUILD == 'true' && env.SONAR_CHANGED_FILES) {
                               sh """
                                   printf '\\nsonar.pullrequest.key=%s\\nsonar.pullrequest.branch=%s\\nsonar.pullrequest.base=%s\\nsonar.inclusions=%s\\n' \\
                                     "${env.CHANGE_ID}" "${env.CHANGE_BRANCH}" "${env.CHANGE_TARGET}" "${env.SONAR_CHANGED_FILES}" >> hybris/config/local.properties
                               """
                           }

                           sh './gradlew ysonarcheck'
                       }

                   }
                }
            }
        }

    }

    post {
        always {
            script {
                sh 'rm -rf build/* project/* devops/* tools/* core-customize/*'
                // Clean up credential files injected during build
                sh 'rm -f "${WORKSPACE}/.npmrc-auth-hybris"'
                sh 'rm -f "${WORKSPACE}/.npmrc-auth-angular"'
            }
        }
        failure {
            script {
                currentBuild.result = "FAILURE"
                if (env.AI_AGENT_URL && env.CHANGE_ID) {
                    sh """
                        curl -s -m 5 -X POST "${env.AI_AGENT_URL}/api/v1/triage-failure" \\
                          -H "Content-Type: application/json" \\
                          -d '{"pr_id":"${env.CHANGE_ID}","build_url":"${env.BUILD_URL}","status":"FAILURE"}' || true
                    """
                }
            }
        }
        unstable {
            script {
                if (env.AI_AGENT_URL && env.CHANGE_ID) {
                    sh """
                        curl -s -m 5 -X POST "${env.AI_AGENT_URL}/api/v1/triage-failure" \\
                          -H "Content-Type: application/json" \\
                          -d '{"pr_id":"${env.CHANGE_ID}","build_url":"${env.BUILD_URL}","status":"UNSTABLE"}' || true
                    """
                }
            }
        }

        fixed {
            script {
                currentBuild.result = "SUCCESS"
            }
        }
    }
}
