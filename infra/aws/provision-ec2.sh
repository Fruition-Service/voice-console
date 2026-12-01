#!/usr/bin/env bash
# Idempotent AWS EC2 + OIDC + SSM provisioner for voice-orchestrator.
# Run after `aws login` (or with valid AWS credentials for Josh's Open Horizons account).
set -euo pipefail

ENV_NAME="staging"
REGION="${AWS_REGION:-ap-southeast-2}"
INSTANCE_TYPE="t3.medium"
REPO_SLUG="Fruition-Service/voice-console"
APP_TAG="voice-orchestrator"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --env) ENV_NAME="$2"; shift 2 ;;
    --region) REGION="$2"; shift 2 ;;
    --instance-type) INSTANCE_TYPE="$2"; shift 2 ;;
    --repo) REPO_SLUG="$2"; shift 2 ;;
    *) echo "Unknown arg: $1" >&2; exit 2 ;;
  esac
done

export AWS_DEFAULT_REGION="$REGION"

echo "==> Checking AWS identity..."
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
echo "    Account: ${ACCOUNT_ID} | Region: ${REGION} | Env: ${ENV_NAME}"

# 1. GitHub OIDC Provider (once per AWS account)
OIDC_ARN="arn:aws:iam::${ACCOUNT_ID}:oidc-provider/token.actions.githubusercontent.com"
if ! aws iam get-open-id-connect-provider --open-id-connect-provider-arn "$OIDC_ARN" >/dev/null 2>&1; then
  echo "==> Creating GitHub OIDC provider..."
  aws iam create-open-id-connect-provider \
    --url https://token.actions.githubusercontent.com \
    --client-id-list sts.amazonaws.com \
    --thumbprint-list 6938fd4d98bab03faadb97b34396831e3780aea1 1c58a3a8518e8759bf075b76b750d4f2df264fcd >/dev/null
else
  echo "==> GitHub OIDC provider already exists."
fi

# 2. IAM Role for GitHub Actions -> SSM deploy
GH_ROLE_NAME="${APP_TAG}-github-deploy"
TRUST_POLICY=$(cat <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": { "Federated": "${OIDC_ARN}" },
      "Action": "sts:AssumeRoleWithWebIdentity",
      "Condition": {
        "StringEquals": { "token.actions.githubusercontent.com:aud": "sts.amazonaws.com" },
        "StringLike": { "token.actions.githubusercontent.com:sub": "repo:${REPO_SLUG}:*" }
      }
    }
  ]
}
EOF
)

if ! aws iam get-role --role-name "$GH_ROLE_NAME" >/dev/null 2>&1; then
  echo "==> Creating IAM role ${GH_ROLE_NAME}..."
  aws iam create-role --role-name "$GH_ROLE_NAME" --assume-role-policy-document "$TRUST_POLICY" >/dev/null
else
  echo "==> Updating trust policy on ${GH_ROLE_NAME}..."
  aws iam update-assume-role-policy --role-name "$GH_ROLE_NAME" --policy-document "$TRUST_POLICY"
fi

DEPLOY_POLICY=$(cat <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["ec2:DescribeInstances"],
      "Resource": "*"
    },
    {
      "Effect": "Allow",
      "Action": ["ssm:SendCommand"],
      "Resource": "arn:aws:ec2:${REGION}:${ACCOUNT_ID}:instance/*",
      "Condition": {
        "StringEquals": { "aws:ResourceTag/App": "${APP_TAG}" }
      }
    },
    {
      "Effect": "Allow",
      "Action": ["ssm:SendCommand"],
      "Resource": "arn:aws:ssm:${REGION}::document/AWS-RunShellScript"
    },
    {
      "Effect": "Allow",
      "Action": ["ssm:GetCommandInvocation", "ssm:ListCommandInvocations"],
      "Resource": "*"
    }
  ]
}
EOF
)
aws iam put-role-policy --role-name "$GH_ROLE_NAME" --policy-name "ssm-deploy" --policy-document "$DEPLOY_POLICY"
GH_ROLE_ARN=$(aws iam get-role --role-name "$GH_ROLE_NAME" --query Role.Arn --output text)

# 3. IAM Role + Instance Profile for EC2 (SSM Session Manager + RunCommand)
EC2_ROLE_NAME="${APP_TAG}-ec2-ssm"
EC2_TRUST='{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"ec2.amazonaws.com"},"Action":"sts:AssumeRole"}]}'
if ! aws iam get-role --role-name "$EC2_ROLE_NAME" >/dev/null 2>&1; then
  echo "==> Creating EC2 IAM role ${EC2_ROLE_NAME}..."
  aws iam create-role --role-name "$EC2_ROLE_NAME" --assume-role-policy-document "$EC2_TRUST" >/dev/null
fi
aws iam attach-role-policy \
  --role-name "$EC2_ROLE_NAME" \
  --policy-arn arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore

if ! aws iam get-instance-profile --instance-profile-name "$EC2_ROLE_NAME" >/dev/null 2>&1; then
  aws iam create-instance-profile --instance-profile-name "$EC2_ROLE_NAME" >/dev/null
  aws iam add-role-to-instance-profile --instance-profile-name "$EC2_ROLE_NAME" --role-name "$EC2_ROLE_NAME"
  echo "    Waiting 10s for IAM instance profile propagation..."
  sleep 10
fi

# 4. Default VPC + Security Group (ports 80 & 443 only; no SSH port 22 exposed)
VPC_ID=$(aws ec2 describe-vpcs --filters "Name=isDefault,Values=true" --query "Vpcs[0].VpcId" --output text)
if [ -z "$VPC_ID" ] || [ "$VPC_ID" = "None" ]; then
  echo "ERROR: No default VPC in ${REGION}. Specify/create a VPC first." >&2
  exit 1
fi

SG_NAME="${APP_TAG}-${ENV_NAME}-sg"
SG_ID=$(aws ec2 describe-security-groups --filters "Name=vpc-id,Values=${VPC_ID}" "Name=group-name,Values=${SG_NAME}" --query "SecurityGroups[0].GroupId" --output text)
if [ -z "$SG_ID" ] || [ "$SG_ID" = "None" ]; then
  echo "==> Creating Security Group ${SG_NAME}..."
  SG_ID=$(aws ec2 create-security-group --group-name "$SG_NAME" --description "HTTP/HTTPS only for ${APP_TAG} (${ENV_NAME})" --vpc-id "$VPC_ID" --query GroupId --output text)
  aws ec2 authorize-security-group-ingress --group-id "$SG_ID" --protocol tcp --port 80 --cidr 0.0.0.0/0 >/dev/null
  aws ec2 authorize-security-group-ingress --group-id "$SG_ID" --protocol tcp --port 443 --cidr 0.0.0.0/0 >/dev/null
fi

# 5. Launch EC2 instance if not already running/stopped for this Environment
EXISTING_ID=$(aws ec2 describe-instances \
  --filters "Name=tag:App,Values=${APP_TAG}" "Name=tag:Environment,Values=${ENV_NAME}" "Name=instance-state-name,Values=pending,running,stopping,stopped" \
  --query "Reservations[0].Instances[0].InstanceId" --output text)

if [ -z "$EXISTING_ID" ] || [ "$EXISTING_ID" = "None" ]; then
  AMI_ID=$(aws ssm get-parameter --name /aws/service/canonical/ubuntu/server/24.04/stable/current/amd64/hvm/ebs-gp3/ami-id --query Parameter.Value --output text)
  USER_DATA=$(base64 <<'USERDATA'
#!/usr/bin/env bash
set -euxo pipefail
export DEBIAN_FRONTEND=noninteractive

# 2 GB swap so Docker builds stay safe on t3.small/t3.medium
if [ ! -f /swapfile ]; then
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

apt-get update
apt-get install -y ca-certificates curl git jq
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" > /etc/apt/sources.list.d/docker.list
apt-get update
apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
systemctl enable --now docker

mkdir -p /root/.ssh /opt/voice-orchestrator
chmod 700 /root/.ssh
if [ ! -f /root/.ssh/id_ed25519_deploy ]; then
  ssh-keygen -t ed25519 -N "" -f /root/.ssh/id_ed25519_deploy -C "ec2-deploy-key"
fi
USERDATA
  )

  echo "==> Launching ${INSTANCE_TYPE} Ubuntu 24.04 EC2 (${ENV_NAME})..."
  INSTANCE_ID=$(aws ec2 run-instances \
    --image-id "$AMI_ID" \
    --instance-type "$INSTANCE_TYPE" \
    --iam-instance-profile "Name=${EC2_ROLE_NAME}" \
    --security-group-ids "$SG_ID" \
    --block-device-mappings '[{"DeviceName":"/dev/sda1","Ebs":{"VolumeSize":30,"VolumeType":"gp3","DeleteOnTermination":true}}]' \
    --user-data "$USER_DATA" \
    --tag-specifications "ResourceType=instance,Tags=[{Key=Name,Value=${APP_TAG}-${ENV_NAME}},{Key=App,Value=${APP_TAG}},{Key=Environment,Value=${ENV_NAME}}]" \
    --query "Instances[0].InstanceId" --output text)

  echo "    Waiting for instance ${INSTANCE_ID} to enter running state..."
  aws ec2 wait instance-running --instance-ids "$INSTANCE_ID"

  ALLOC_ID=$(aws ec2 allocate-address --domain vpc --tag-specifications "ResourceType=elastic-ip,Tags=[{Key=Name,Value=${APP_TAG}-${ENV_NAME}-eip},{Key=App,Value=${APP_TAG}},{Key=Environment,Value=${ENV_NAME}}]" --query AllocationId --output text)
  aws ec2 associate-address --instance-id "$INSTANCE_ID" --allocation-id "$ALLOC_ID" >/dev/null
else
  INSTANCE_ID="$EXISTING_ID"
  echo "==> Found existing EC2 instance: ${INSTANCE_ID}"
fi

PUBLIC_IP=$(aws ec2 describe-instances --instance-ids "$INSTANCE_ID" --query "Reservations[0].Instances[0].PublicIpAddress" --output text)

cat <<SUMMARY

================================================================
Provisioning complete!
  Environment:        ${ENV_NAME}
  Instance ID:        ${INSTANCE_ID}
  Public Elastic IP:  ${PUBLIC_IP}
  GitHub OIDC Role:   ${GH_ROLE_ARN}
================================================================

Next steps:
1. Point your Cloudflare DNS A record for your subdomain -> ${PUBLIC_IP}
   (Start with DNS-only / gray cloud so Caddy gets its Let's Encrypt cert cleanly,
    or enable Full Strict SSL once issued.)
2. Add GitHub Environment '${ENV_NAME}' variables (Settings -> Environments -> ${ENV_NAME}):
     AWS_DEPLOY_ROLE_ARN = ${GH_ROLE_ARN}
     AWS_REGION          = ${REGION}
3. Once SSM finishes booting (~60s), print the EC2 deploy public key & write /opt/voice-orchestrator/.env:
     aws ssm start-session --target ${INSTANCE_ID}
     sudo cat /root/.ssh/id_ed25519_deploy.pub   # add as read-only Deploy Key in GitHub
     sudo cp /opt/voice-orchestrator/.env.example /opt/voice-orchestrator/.env
     sudo nano /opt/voice-orchestrator/.env      # set APP_DOMAIN, POSTGRES_PASSWORD, COOKIE_SECURE=true, API keys
SUMMARY
