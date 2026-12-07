import argparse
import importlib.util
import json
import os
import re
import secrets
import subprocess
import sys
from pathlib import Path, PurePosixPath
from urllib.parse import parse_qs, quote, urlencode, urlsplit

ROOT = Path(__file__).resolve().parents[1]
ACTIVE_TARGET = None


def load_target(project_root=ROOT, require_files=False):
    spec = importlib.util.spec_from_file_location("bootstrap_eks_target", Path(__file__).with_name("eks_target.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.load_target(project_root, require_files=require_files)


def command_environment():
    environment = os.environ.copy()
    if ACTIVE_TARGET:
        for name in list(environment):
            if name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN", "AWS_SECURITY_TOKEN",
                        "TF_DATA_DIR", "TF_WORKSPACE") or name.startswith("TF_CLI_ARGS"):
                environment.pop(name, None)
        environment.update({
            "AWS_PROFILE": ACTIVE_TARGET["profile"], "AWS_REGION": ACTIVE_TARGET["region"],
            "AWS_DEFAULT_REGION": ACTIVE_TARGET["region"], "AWS_PAGER": "", "AWS_CLI_AUTO_PROMPT": "off",
            "TF_ROOT": str(ACTIVE_TARGET["terraform_root"]), "KUBECONFIG": str(ACTIVE_TARGET["kubeconfig"]),
            "MEEPS_EKS_TF_ROOT": str(ACTIVE_TARGET["terraform_root"]),
            "MEEPS_EKS_EXPECTED_ACCOUNT": ACTIVE_TARGET["account_id"],
            "MEEPS_EKS_REGION": ACTIVE_TARGET["region"],
            "MEEPS_EKS_KUBECONFIG": str(ACTIVE_TARGET["kubeconfig"]),
        })
    return environment


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


REMOTE = r'''
import json
import sys

import psycopg2
from psycopg2.extensions import encrypt_password

stage = "administrator connection"


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


try:
    data = json.load(sys.stdin)

    connection = {
        "host": data["host"],
        "port": data["port"],
        "dbname": "users_posts",
        "sslmode": "verify-full",
        "sslrootcert": data["ca_file"],
        "connect_timeout": 10,
    }

    admin = psycopg2.connect(
        **connection,
        user=data["admin"]["username"],
        password=data["admin"]["password"],
    )

    require(admin.info.ssl_in_use, "Administrator connection must use TLS")

    stage = "application role initialization"

    with admin:
        with admin.cursor() as cursor:
            cursor.execute("""
                SELECT rolcanlogin, rolsuper, rolcreatedb,
                       rolcreaterole, rolreplication, rolbypassrls,
                       EXISTS (
                           SELECT 1 FROM pg_auth_members
                           WHERE member = pg_roles.oid
                       )
                FROM pg_roles
                WHERE rolname = 'meeps_app'
            """)

            role = cursor.fetchone()

            if role is not None:
                require(role == (
                    True, False, False, False,
                    False, False, False
                ), "Existing application role has unexpected privileges")

            verifier = encrypt_password(
                data["app_password"],
                "meeps_app",
                scope=admin,
                algorithm="scram-sha-256",
            )

            if role is None:
                cursor.execute(
                    "CREATE ROLE meeps_app LOGIN PASSWORD %s",
                    (verifier,),
                )
            else:
                cursor.execute(
                    "ALTER ROLE meeps_app PASSWORD %s",
                    (verifier,),
                )

            cursor.execute(
                "GRANT CONNECT ON DATABASE users_posts TO meeps_app"
            )

            cursor.execute(
                "GRANT USAGE, CREATE ON SCHEMA public TO meeps_app"
            )

    admin.close()

    stage = "application connection"

    app = psycopg2.connect(
        **connection,
        user="meeps_app",
        password=data["app_password"],
    )

    require(app.info.ssl_in_use, "Application connection must use TLS")

    with app.cursor() as cursor:
        cursor.execute("SELECT current_user, current_database()")

        require(cursor.fetchone() == ("meeps_app", "users_posts"), "Unexpected database connection identity")

        stage = "migration permission validation"

        cursor.execute("""
            CREATE TABLE public.meeps_bootstrap_probe (
                id integer
            )
        """)

    # Prove schema creation permission without leaving a table.
    app.rollback()
    app.close()

    print("DATABASE_ROLE_INITIALIZATION_PASSED")
    print("VERIFIED_TLS_CONNECTION_PASSED")
    print("MIGRATION_PERMISSION_PROBE_PASSED")

except Exception as exc:
    print(
        f"BOOTSTRAP_FAILED: {stage} ({type(exc).__name__})",
        file=sys.stderr,
    )
    sys.exit(1)
'''


def run(args, payload=None):
    result = subprocess.run(
        args,
        input=payload,
        text=True,
        capture_output=True,
        check=False,
        env=command_environment(),
    )

    if result.returncode:
        raise RuntimeError("Subprocess failed; raw output suppressed")

    return result.stdout.strip()


def aws(*args, payload=None, region=None):
    command = ["aws", *args]
    if region is not None:
        command.extend(["--region", region])
    if ACTIVE_TARGET:
        command.extend(["--profile", ACTIVE_TARGET["profile"]])

    return run(
        [*command, "--no-cli-pager", "--no-cli-auto-prompt"],
        payload,
    )


def secret_target(arn):
    parts = arn.split(":", 5)
    if (
        len(parts) != 6
        or parts[0] != "arn"
        or not parts[1].startswith("aws")
        or parts[2] != "secretsmanager"
        or not re.fullmatch(r"[a-z]{2}(?:-[a-z]+)+-\d+", parts[3])
        or not re.fullmatch(r"\d{12}", parts[4])
        or not parts[5].startswith("secret:")
        or not parts[5][len("secret:"):]
    ):
        raise RuntimeError("Expected a complete Secrets Manager secret ARN")
    return parts[1], parts[3], parts[4]


def validate_secret_targets(admin_arn, app_arn, configured_target):
    target = secret_target(app_arn)
    if admin_arn == app_arn or secret_target(admin_arn) != target:
        raise RuntimeError("Administrator and application secrets must be distinct and share an account and Region")

    if target != ("aws", configured_target["region"], configured_target["account_id"]):
        raise RuntimeError("Database secrets do not belong to the configured destination")
    return target


def validate_target(admin_arn, app_arn, caller, kubeconfig, configured_target, cluster):
    partition, region, account = validate_secret_targets(admin_arn, app_arn, configured_target)
    if caller.get("Account") != account:
        raise RuntimeError("AWS credentials target a different account from the database secrets")

    clusters = kubeconfig.get("clusters", [])
    contexts = kubeconfig.get("contexts", [])
    if len(clusters) != 1 or len(contexts) != 1:
        raise RuntimeError("Expected one selected Kubernetes cluster and context")

    cluster_name = clusters[0].get("name", "")
    expected_arn = f"arn:{partition}:eks:{region}:{account}:cluster/{configured_target['cluster_name']}"
    if (
        cluster_name != expected_arn
        or contexts[0].get("context", {}).get("cluster") != expected_arn
    ):
        raise RuntimeError("Selected kubeconfig targets a different destination cluster")
    require(cluster.get("arn") == expected_arn and cluster.get("name") == configured_target["cluster_name"],
            "AWS cluster metadata does not identify the configured destination")
    endpoint = clusters[0].get("cluster", {}).get("server")
    require(isinstance(endpoint, str) and endpoint.startswith("https://")
            and endpoint == cluster.get("endpoint"),
            "Selected kubeconfig endpoint does not match the destination AWS cluster")
    return region


def validate_ca_file(value):
    path = PurePosixPath(value)
    if (
        not value
        or not path.is_absolute()
        or ".." in path.parts
        or path.parent != PurePosixPath("/mnt/rds-ca")
        or path.suffix != ".pem"
        or any(character.isspace() or ord(character) < 32 for character in value)
    ):
        raise RuntimeError("CA file must be an absolute PEM path inside the pod's /mnt/rds-ca mount")
    return str(path)


def database_url(host, port, password, ca_file):
    query = urlencode({
        "sslmode": "verify-full",
        "sslrootcert": ca_file,
    })
    return (
        f"postgresql://meeps_app:{quote(password, safe='')}"
        f"@{host}:{port}/users_posts?{query}"
    )


def read_secret(arn):
    _, region, _ = secret_target(arn)
    return json.loads(aws(
        "secretsmanager", "get-secret-value",
        "--secret-id", arn,
        "--version-stage", "AWSCURRENT",
        "--query", "SecretString",
        "--output", "text",
        region=region,
    ))


def main(argv=None):
    global ACTIVE_TARGET
    parser = argparse.ArgumentParser(description="Bootstrap application credentials for the selected EKS/RDS environment.")
    parser.add_argument("directory", type=Path, help="Directory containing rds.json, identity.json, and master-secret-arn.txt")
    parser.add_argument(
        "--ca-file",
        default=None,
        help="PEM path inside the pod's /mnt/rds-ca mount; defaults to MEEPS_RDS_CA_FILE or the configured destination CA",
    )
    args = parser.parse_args(argv)
    stage = "preflight"

    try:
        ACTIVE_TARGET = load_target(ROOT, require_files=True)
        ca_file = validate_ca_file(args.ca_file or os.environ.get("MEEPS_RDS_CA_FILE") or ACTIVE_TARGET["ca_file"])
        history = subprocess.run(
            ["aws", "configure", "get", "cli_history", "--profile", ACTIVE_TARGET["profile"]],
            capture_output=True,
            text=True,
            check=False,
            env=command_environment(),
        )

        if history.stdout.strip().lower() == "enabled":
            raise RuntimeError("AWS CLI history enabled")

        directory = args.directory

        db = json.loads((directory / "rds.json").read_text())
        identity = json.loads((directory / "identity.json").read_text())

        admin_arn = (
            directory / "master-secret-arn.txt"
        ).read_text().strip()

        app_arn = identity["secret_arn"]

        _, region, _ = validate_secret_targets(admin_arn, app_arn, ACTIVE_TARGET)
        caller = json.loads(aws("sts", "get-caller-identity", "--output", "json", region=region))
        require(caller.get("Account") == ACTIVE_TARGET["account_id"],
                "AWS credentials do not belong to the configured destination account")
        cluster = json.loads(aws("eks", "describe-cluster", "--name", ACTIVE_TARGET["cluster_name"],
                                 "--output", "json", region=region))["cluster"]
        kubeconfig = json.loads(run(["kubectl", "--kubeconfig", str(ACTIVE_TARGET["kubeconfig"]),
                                     "config", "view", "--minify", "--output", "json"]))
        validate_target(admin_arn, app_arn, caller, kubeconfig, ACTIVE_TARGET, cluster)

        host = db["address"]
        port = db["port"]

        require(db["database_name"] == "users_posts", "Unexpected database name")
        require(port == 5432, "Unexpected database port")
        require(db["publicly_accessible"] is False, "Database must remain private")

        stage = "existing application secret verification"

        current = read_secret(app_arn)

        if current.get("database_url") != "NOT_CONFIGURED":
            url = urlsplit(current["database_url"])

            require(url.scheme in ("postgresql", "postgresql+psycopg2")
                    and url.hostname == host and url.port == port and url.username == "meeps_app"
                    and url.path == "/users_posts", "Initialized secret targets an unexpected database")
            query = parse_qs(url.query)
            require(query.get("sslmode") == ["verify-full"] and query.get("sslrootcert") == [ca_file],
                    "Initialized secret must retain verified TLS and the selected CA")

            print("APPLICATION_SECRET_ALREADY_INITIALIZED")
            print("Proceed to CSI validation without rotating credentials.")
            return

        stage = "administrator credential retrieval"

        admin = read_secret(admin_arn)

        require(admin["username"] == "meeps_admin", "Unexpected RDS administrator identity")

        password = secrets.token_urlsafe(36)

        payload = json.dumps({
            "host": host,
            "port": port,
            "admin": admin,
            "app_password": password,
            "ca_file": ca_file,
        })

        stage = "database bootstrap"

        result = subprocess.run(
            [
                "kubectl", "--kubeconfig", str(ACTIVE_TARGET["kubeconfig"]), "exec", "-i",
                "-n", "meeps-dev",
                "meeps-db-bootstrap",
                "--", "python", "-c", REMOTE,
            ],
            input=payload,
            capture_output=True,
            text=True,
            check=False,
            env=command_environment(),
        )

        if result.returncode:
            # Only allow the explicitly sanitized diagnostic message.
            for line in result.stderr.splitlines():
                if re.fullmatch(
                    r"BOOTSTRAP_FAILED: (administrator connection|application role initialization|"
                    r"application connection|migration permission validation) \([A-Za-z][A-Za-z0-9_]*\)", line
                ):
                    print(line, file=sys.stderr)

            raise RuntimeError("Database bootstrap failed")

        for marker in [
            "DATABASE_ROLE_INITIALIZATION_PASSED",
            "VERIFIED_TLS_CONNECTION_PASSED",
            "MIGRATION_PERMISSION_PROBE_PASSED",
        ]:
            require(marker in result.stdout.splitlines(), "Database bootstrap validation marker missing")
            print(marker)

        stage = "application secret storage"

        url = database_url(host, port, password, ca_file)

        secret = json.dumps({
            "database_url": url,
        })

        aws(
            "secretsmanager", "put-secret-value",
            "--secret-id", app_arn,
            "--secret-string", "file:///dev/stdin",
            "--output", "json",
            payload=secret,
            region=region,
        )

        print("APPLICATION_SECRET_STORED")
        print("DATABASE_CREDENTIAL_BOOTSTRAP_PASSED")

    except Exception as exc:  # noqa: BLE001 -- never expose credential-related exception values.
        print(
            f"STOP: {stage} ({type(exc).__name__})",
            file=sys.stderr,
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
