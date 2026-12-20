# Student Registration System - CI/CD with GitHub Actions, Docker, Amazon ECR and EC2

A Python Flask + MongoDB Atlas student registration application, deployed
automatically with a GitHub Actions CI/CD pipeline. Every push to `main`
runs the tests, builds a Docker image tagged with the Git commit SHA,
pushes it to Amazon ECR, deploys it to an EC2 instance over SSH, verifies
the `/health` endpoint, and emails the result.

## Architecture

```text
Push to main
  -> GitHub Actions
       -> Checkout
       -> Install dependencies (requirements.txt)
       -> Run pytest            (failure stops the pipeline here)
       -> Build Docker image    (tagged with the commit SHA)
       -> Push image to Amazon ECR
       -> SSH into EC2
            -> Log in to ECR using the EC2 IAM instance role
            -> Pull the new image
            -> Stop and remove the old container
            -> Run the new container (--restart unless-stopped, port 5000)
            -> Poll http://localhost:5000/health until it returns 200
       -> Verify http://<EC2_HOST>:5000/health from the runner
       -> Send success / failure email
```

## Application

- Flask app (`app.py`) with routes `/`, `/add`, `/update/<student_id>`,
  `/delete/<student_id>` and `/health`.
- `/health` pings MongoDB and returns HTTP 200 with
  `{"status": "ok", "database": "connected"}` when the database is
  reachable, otherwise HTTP 503. The pipeline only reports success when
  this check passes after deployment.
- Data is stored in MongoDB Atlas (database `student_db`, collection
  `students`).
- The app listens on `0.0.0.0:5000`. Debug mode is controlled by the
  `FLASK_DEBUG` environment variable and is off in deployment.

## Tests

`test_app.py` uses pytest with a fake in-memory MongoDB, so the tests
never touch a real database. They cover the home page, adding, updating
and deleting a student, and both the success and failure cases of
`/health`. If any test fails, the pipeline stops before building or
deploying anything.

## Docker

The `Dockerfile` uses `python:3.12-slim`, installs `requirements.txt`,
copies only `app.py` and `templates/`, runs as a non-root user and
exposes port 5000. `.dockerignore` keeps `.env`, virtual environments and
other local files out of the image, so no secrets are baked into it.

## AWS setup

Region used: Asia Pacific (Mumbai), `ap-south-1`.

1. **Amazon ECR** — the private repository `flask-practice` holds the
   Docker images, one per commit SHA.
2. **EC2 instance** — Amazon Linux 2023 with Docker installed and
   running, and the AWS CLI available for the ECR login on the host.
   The SSH user is `ec2-user`.
3. **IAM instance role** — `flask-practice-ec2-ecr-role`, attached to
   the EC2 instance with permission to pull from ECR
   (`AmazonEC2ContainerRegistryReadOnly`), so the instance can
   authenticate to ECR without stored access keys.
4. **Security group** — inbound port 5000 for the application and health
   check, and port 22 for the SSH deployment from GitHub Actions.
5. **SSH key pair** — the private key is stored only as a GitHub Secret.

## GitHub Secrets

Configured under **Settings → Secrets and variables → Actions**. No
secret values are committed to this repository.

| Secret | Purpose |
| --- | --- |
| `AWS_ACCESS_KEY_ID` | AWS credentials used by GitHub Actions to push to ECR |
| `AWS_SECRET_ACCESS_KEY` | AWS credentials used by GitHub Actions to push to ECR |
| `AWS_SESSION_TOKEN` | Only if temporary (session) AWS credentials are used |
| `AWS_REGION` | AWS region, `ap-south-1` |
| `ECR_REPOSITORY` | ECR repository name, `flask-practice` |
| `EC2_HOST` | EC2 public IP address or DNS name |
| `EC2_USER` | SSH user, `ec2-user` (Amazon Linux 2023) |
| `EC2_SSH_KEY` | Private SSH key for the EC2 instance |
| `MONGO_URI` | MongoDB Atlas connection string |
| `SECRET_KEY` | Flask secret key |
| `SMTP_USERNAME` | Brevo SMTP login used to send notifications |
| `SMTP_PASSWORD` | Brevo SMTP key |
| `EMAIL_FROM` | Verified sender address in Brevo |
| `EMAIL_TO` | Address that receives success and failure emails |

`.env.example` documents the environment variables the app needs, with
placeholder values only.

## Pipeline stages

The workflow is `.github/workflows/ci-cd.yml` and triggers on every push
to `main`:

1. Checkout the code.
2. Set up Python 3.12 and install dependencies from `requirements.txt`.
3. Run pytest. A failure stops the pipeline — nothing is built or deployed.
4. Configure AWS credentials from GitHub Secrets and log in to ECR.
5. Build the Docker image, tagged with the full Git commit SHA.
6. Push the image to Amazon ECR.
7. Deploy to EC2 over SSH: log in to ECR with the instance role, pull
   the new image, stop and remove the old `flask-practice` container,
   and run the new one with `--restart unless-stopped` and port
   `5000:5000`, passing `MONGO_URI` and `SECRET_KEY` as environment
   variables.
8. Verify deployment by polling `/health` on the EC2 host and then from
   the GitHub Actions runner. The pipeline fails if the health check
   does not pass.
9. Send a customized email:
   - **Success** — commit SHA, branch, ECR image tag, EC2 target,
     health-check URL and a link to the pipeline run.
   - **Failure** — the stage that failed, commit SHA, branch and a link
     to the pipeline run and logs.

SSH was chosen for deployment because it is simple, transparent in the
pipeline logs, and lets the EC2 instance pull from ECR using its IAM
instance role instead of stored AWS keys on the host.

## Running locally

```bash
python -m venv venv
# activate the virtual environment, then:
pip install -r requirements.txt
pytest -q
```

Create a local `.env` file (never commit it) based on `.env.example`:

```text
MONGO_URI=mongodb+srv://<username>:<password>@<cluster>/student_db?retryWrites=true&w=majority
SECRET_KEY=replace-with-a-long-random-secret
FLASK_DEBUG=false
```

Then run:

```bash
python app.py
# open http://localhost:5000 and http://localhost:5000/health
```

Or with Docker:

```bash
docker build -t flask-practice:test .
docker run --rm -p 5000:5000 --env-file .env flask-practice:test
```

## Security notes

- No passwords, access keys, SSH keys or connection strings are committed
  to this repository; everything sensitive lives in GitHub Secrets or a
  local `.env` file excluded by `.gitignore` and `.dockerignore`.
- The EC2 instance pulls from ECR through its IAM instance role, so no
  long-lived AWS keys are stored on the host.
- The container runs as a non-root user and Flask debug mode is off in
  deployment.
