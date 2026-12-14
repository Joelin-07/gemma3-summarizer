// Gemma 3 4B summarizer — UAT pipeline
// Jenkins job: echo / uat / gemma3-summarizer / deploy  ("Pipeline script from SCM")
//
// Uses the Jenkins agent's existing tools and permissions (docker, aws CLI with
// the agent's IAM role, kubectl default context). Touches ONLY:
//   - ECR repo   echo/gemma3-summarizer-uat
//   - echo-uat   Deployment/Service/Secret named gemma3-summarizer-uat*
//   - the local Docker image it built (no global prune)
//
// Jenkins credential needed (in the gemma3-summarizer folder):
//   gemma3-llama-api-key  (Secret text) — the API key clients must send

// Models selectable in the MODEL parameter. Each is a public (non-gated) GGUF,
// pinned to an exact Hugging Face commit and verified by SHA-256 at build time.
// Only one model runs at a time: deploy replaces the pod with the chosen model.
def MODELS = [
    'gemma3-4b'  : [repo: 'bartowski/google_gemma-3-4b-it-GGUF', rev: '71506238f970075ca85125cd749c28b1b0eee84e',
                    file: 'google_gemma-3-4b-it-Q4_0.gguf', sha256: '824eac1a66f41074afa1e4dc8834216505c32175878b44a929c50c1baf05720e',
                    alias: 'gemma-3-4b-it'],
    'gemma3n-e2b': [repo: 'unsloth/gemma-3n-E2B-it-GGUF', rev: 'd7bd20d510eff26f3f95260c50f032fee8931a35',
                    file: 'gemma-3n-E2B-it-Q4_0.gguf', sha256: '257b9e470a88e287aa72968726701142264f0092fd5af74f256e9c1ce522a06a',
                    alias: 'gemma-3n-e2b-it'],
    'qwen3-1.7b' : [repo: 'unsloth/Qwen3-1.7B-GGUF', rev: 'd7f544eead698dbd1f15126ef60b45a1e1933222',
                    file: 'Qwen3-1.7B-Q4_0.gguf', sha256: 'c876f159707a4e4f70e045106c69db15bfc935a4981706fd4f65c6e7ea1e81c5',
                    alias: 'qwen3-1.7b'],
]

pipeline {
    agent any

    parameters {
        choice(name: 'ACTION',
               choices: ['check', 'deploy', 'status', 'stop', 'start', 'delete'],
               description: '''check  = read-only: permissions, node capacity, agent disk
deploy = build image, push to ECR, apply to echo-uat, smoke test
status = show our pod, events and recent logs
stop   = scale to 0 (frees the node capacity, keeps everything else)
start  = scale back to 1
delete = remove our Deployment, Service and Secret (needs CONFIRM_DELETE)''')
        choice(name: 'MODEL',
               choices: ['gemma3-4b', 'gemma3n-e2b', 'qwen3-1.7b'],
               description: '''Model to build and deploy (used by ACTION=deploy only; one model runs at a time)
gemma3-4b   = Gemma 3 4B Instruct, Q4_0 (current, best quality)
gemma3n-e2b = Gemma 3n E2B Instruct, Q4_0 (~2B effective, faster)
qwen3-1.7b  = Qwen3 1.7B, Q4_0, thinking disabled (fastest)''')
        booleanParam(name: 'CONFIRM_DELETE', defaultValue: false,
                     description: 'Must be ticked for ACTION=delete.')
    }

    options {
        disableConcurrentBuilds()
        timeout(time: 90, unit: 'MINUTES')
        buildDiscarder(logRotator(numToKeepStr: '30'))
    }

    environment {
        AWS_REGION      = 'ap-south-1'
        ECR_REPO        = 'echo/gemma3-summarizer-uat'
        K8S_NAMESPACE   = 'echo-uat'
        APP_NAME        = 'gemma3-summarizer-uat'
        API_SECRET_NAME = 'gemma3-summarizer-uat-api-key'
        MANIFEST        = 'k8s/gemma3-summarizer.yaml'
        // Local port on the Jenkins agent for the smoke test port-forward.
        PF_PORT         = '18080'
    }

    stages {

        stage('Check (read-only)') {
            when { expression { params.ACTION == 'check' } }
            steps {
                sh '''
                    set +e
                    echo "== Tools =="
                    docker version --format 'docker {{.Server.Version}}'
                    aws --version
                    kubectl version --client
                    echo "== AWS identity =="
                    aws sts get-caller-identity --query Arn --output text
                    echo "== kubectl context =="
                    kubectl config current-context
                    echo "== Permissions in ${K8S_NAMESPACE} (yes/no) =="
                    for r in deployments services secrets; do
                      for v in get create patch delete; do
                        printf '%-8s %-12s %s\n' "$v" "$r" "$(kubectl auth can-i $v $r -n ${K8S_NAMESPACE})"
                      done
                    done
                    printf '%-8s %-12s %s\n' create pods/portforward "$(kubectl auth can-i create pods/portforward -n ${K8S_NAMESPACE})"
                    echo "== Spot nodes (allocatable) =="
                    kubectl get nodes -l eks.amazonaws.com/capacityType=SPOT -L node.kubernetes.io/instance-type
                    kubectl get nodes -l eks.amazonaws.com/capacityType=SPOT -o custom-columns=NAME:.metadata.name,CPU:.status.allocatable.cpu,MEM:.status.allocatable.memory
                    echo "== Spot nodes (already requested by pods; our pod needs 3 CPU / 5Gi free on one node) =="
                    for n in $(kubectl get nodes -l eks.amazonaws.com/capacityType=SPOT -o name); do
                      echo "--- $n"
                      kubectl describe "$n" | grep -A 6 'Allocated resources'
                    done
                    echo "== Our resources (expected: none on first run) =="
                    kubectl get deployment,service,secret -n ${K8S_NAMESPACE} -l app=${APP_NAME}
                    kubectl get secret ${API_SECRET_NAME} -n ${K8S_NAMESPACE}
                    echo "== Our ECR repo =="
                    aws ecr describe-repositories --region ${AWS_REGION} --repository-names ${ECR_REPO} --query 'repositories[0].repositoryUri' --output text
                    echo "== Agent disk (needs ~10 GB free for the build) =="
                    df -h "$WORKSPACE" /var/lib/docker 2>/dev/null
                    exit 0
                '''
            }
        }

        stage('Resolve registry & model') {
            when { expression { params.ACTION == 'deploy' } }
            steps {
                script {
                    // Looked up at run time so the AWS account ID is not stored in this repo.
                    def account = sh(returnStdout: true, script: 'aws sts get-caller-identity --query Account --output text').trim()
                    env.ECR_REGISTRY = "${account}.dkr.ecr.${env.AWS_REGION}.amazonaws.com"
                    def m = MODELS[params.MODEL]
                    if (m == null) { error("Unknown MODEL: ${params.MODEL}") }
                    env.MODEL_REPO     = m.repo
                    env.MODEL_REVISION = m.rev
                    env.MODEL_FILE     = m.file
                    env.MODEL_SHA256   = m.sha256
                    env.MODEL_ALIAS    = m.alias
                    env.IMAGE_TAG      = "v${env.BUILD_NUMBER}-${params.MODEL}"
                    echo "Model: ${params.MODEL} -> ${m.repo}@${m.rev}/${m.file} (alias ${m.alias}), image tag ${env.IMAGE_TAG}"
                }
            }
        }

        stage('ECR repo') {
            when { expression { params.ACTION == 'deploy' } }
            steps {
                sh '''
                    set -e
                    if aws ecr describe-repositories --region ${AWS_REGION} --repository-names ${ECR_REPO} >/dev/null 2>&1; then
                      echo "ECR repo ${ECR_REPO} exists"
                    else
                      echo "Creating ECR repo ${ECR_REPO}"
                      aws ecr create-repository --region ${AWS_REGION} --repository-name ${ECR_REPO} --image-tag-mutability MUTABLE --image-scanning-configuration scanOnPush=false >/dev/null
                      aws ecr put-lifecycle-policy --region ${AWS_REGION} --repository-name ${ECR_REPO} --lifecycle-policy-text '{"rules":[{"rulePriority":1,"description":"Keep only the last 3 images","selection":{"tagStatus":"any","countType":"imageCountMoreThan","countNumber":3},"action":{"type":"expire"}}]}' >/dev/null
                    fi
                '''
            }
        }

        stage('Build & push image') {
            when { expression { params.ACTION == 'deploy' } }
            steps {
                sh '''
                    set -e
                    IMAGE="${ECR_REGISTRY}/${ECR_REPO}:${IMAGE_TAG}"
                    aws ecr get-login-password --region ${AWS_REGION} | docker login --username AWS --password-stdin ${ECR_REGISTRY}
                    docker build --platform linux/amd64 --build-arg MODEL_REPO="$MODEL_REPO" --build-arg MODEL_REVISION="$MODEL_REVISION" --build-arg MODEL_FILE="$MODEL_FILE" --build-arg MODEL_SHA256="$MODEL_SHA256" -f docker/Dockerfile -t "$IMAGE" docker/
                    docker push "$IMAGE"
                '''
            }
            post {
                always {
                    // Remove only the image this build created (it is safely in ECR).
                    sh 'docker rmi "${ECR_REGISTRY}/${ECR_REPO}:${IMAGE_TAG}" >/dev/null 2>&1 || true'
                }
            }
        }

        stage('Apply to echo-uat') {
            when { expression { params.ACTION == 'deploy' } }
            steps {
                withCredentials([string(credentialsId: 'gemma3-llama-api-key', variable: 'LLAMA_API_KEY')]) {
                    sh '''
                        set -e
                        kubectl create secret generic ${API_SECRET_NAME} -n ${K8S_NAMESPACE} --from-literal=LLAMA_API_KEY="$LLAMA_API_KEY" --dry-run=client -o yaml | kubectl apply -f -
                    '''
                }
                sh '''
                    set -e
                    IMAGE="${ECR_REGISTRY}/${ECR_REPO}:${IMAGE_TAG}"
                    sed -e "s#IMAGE_PLACEHOLDER#${IMAGE}#" -e "s#MODEL_ALIAS_PLACEHOLDER#${MODEL_ALIAS}#" ${MANIFEST} | kubectl apply -f -
                    if ! kubectl rollout status deployment/${APP_NAME} -n ${K8S_NAMESPACE} --timeout=20m; then
                      echo "Rollout did not finish. Pod details:"
                      kubectl describe pod -n ${K8S_NAMESPACE} -l app=${APP_NAME} | tail -n 40
                      kubectl logs -n ${K8S_NAMESPACE} -l app=${APP_NAME} --tail=50 || true
                      exit 1
                    fi
                '''
            }
        }

        stage('Smoke test') {
            when { expression { params.ACTION == 'deploy' } }
            steps {
                withCredentials([string(credentialsId: 'gemma3-llama-api-key', variable: 'LLAMA_API_KEY')]) {
                    sh '''
                        set -e
                        kubectl port-forward svc/${APP_NAME} ${PF_PORT}:8080 -n ${K8S_NAMESPACE} > pf.log 2>&1 &
                        PF_PID=$!
                        trap 'kill $PF_PID 2>/dev/null || true' EXIT
                        BASE="http://127.0.0.1:${PF_PORT}"
                        for i in $(seq 1 30); do
                          curl -fsS "$BASE/health" >/dev/null 2>&1 && break
                          sleep 2
                        done
                        echo "== /health =="
                        curl -fsS "$BASE/health"; echo
                        echo "== Request without API key (expect 401) =="
                        CODE=$(curl -s -o /dev/null -w '%{http_code}' "$BASE/v1/models")
                        echo "HTTP $CODE"
                        [ "$CODE" = "401" ] || { echo "API key is not being enforced"; exit 1; }
                        echo "== Summary test =="
                        curl -fsS "$BASE/v1/chat/completions" -H "Authorization: Bearer $LLAMA_API_KEY" -H 'Content-Type: application/json' -d '{"model":"'"$MODEL_ALIAS"'","temperature":0.2,"max_tokens":200,"messages":[{"role":"system","content":"Summarize the customer-support conversation in English in 2 sentences."},{"role":"user","content":"Customer: My order 4521 arrived damaged.\\nAgent: Sorry! I have issued a replacement, arriving by Friday."}]}' > smoke.json
                        cat smoke.json; echo
                        grep -q '"content"' smoke.json
                    '''
                }
            }
        }

        stage('Status') {
            when { expression { params.ACTION in ['status', 'stop', 'start'] } }
            steps {
                script {
                    if (params.ACTION == 'stop') {
                        sh 'kubectl scale deployment/${APP_NAME} -n ${K8S_NAMESPACE} --replicas=0'
                    } else if (params.ACTION == 'start') {
                        sh '''
                            kubectl scale deployment/${APP_NAME} -n ${K8S_NAMESPACE} --replicas=1
                            kubectl rollout status deployment/${APP_NAME} -n ${K8S_NAMESPACE} --timeout=20m
                        '''
                    }
                }
                sh '''
                    set +e
                    kubectl get deployment,service,pods -n ${K8S_NAMESPACE} -l app=${APP_NAME} -o wide
                    kubectl get events -n ${K8S_NAMESPACE} --field-selector involvedObject.kind=Pod --sort-by=.lastTimestamp | grep ${APP_NAME} | tail -n 15
                    kubectl logs -n ${K8S_NAMESPACE} -l app=${APP_NAME} --tail=30
                    exit 0
                '''
            }
        }

        stage('Delete') {
            when { expression { params.ACTION == 'delete' } }
            steps {
                script {
                    if (!params.CONFIRM_DELETE) {
                        error('Tick CONFIRM_DELETE to delete the gemma3-summarizer-uat resources.')
                    }
                }
                sh '''
                    kubectl delete deployment ${APP_NAME} -n ${K8S_NAMESPACE} --ignore-not-found
                    kubectl delete service ${APP_NAME} -n ${K8S_NAMESPACE} --ignore-not-found
                    kubectl delete secret ${API_SECRET_NAME} -n ${K8S_NAMESPACE} --ignore-not-found
                    echo "ECR repo ${ECR_REPO} is kept (only the last 3 images are retained)."
                '''
            }
        }
    }

    post {
        always {
            archiveArtifacts artifacts: 'smoke.json,pf.log', allowEmptyArchive: true
        }
    }
}
