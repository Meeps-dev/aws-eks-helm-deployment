import json
import os
import secrets
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit, parse_qs


REMOTE = r'''
import json
import sys

import psycopg2
from psycopg2.extensions import encrypt_password

stage = "administrator connection"

try:
    data = json.load(sys.stdin)

    connection = {
        "host": data["host"],
        "port": data["port"],
        "dbname": "users_posts",
        "sslmode": "verify-full",
        "sslrootcert": "/mnt/rds-ca/eu-west-2-bundle.pem",
        "connect_timeout": 10,
    }

    admin = psycopg2.connect(
        **connection,
        user=data["admin"]["username"],
        password=data["admin"]["password"],
    )

    assert admin.info.ssl_in_use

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
                assert role == (
                    True, False, False, False,
                    False, False, False
                )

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

    assert app.info.ssl_in_use

    with app.cursor() as cursor:
        cursor.execute("SELECT current_user, current_database()")

        assert cursor.fetchone() == ("meeps_app", "users_posts")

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
    )

    if result.returncode:
        raise RuntimeError("Subprocess failed; raw output suppressed")

    return result.stdout.strip()


def aws(*args, payload=None):
    return run(
        ["aws", *args, "--no-cli-pager", "--no-cli-auto-prompt"],
        payload,
    )


def read_secret(arn):
    return json.loads(aws(
        "secretsmanager", "get-secret-value",
        "--secret-id", arn,
        "--version-stage", "AWSCURRENT",
        "--query", "SecretString",
        "--output", "text",
    ))


def main():
    stage = "preflight"

    try:
        history = subprocess.run(
            ["aws", "configure", "get", "cli_history"],
            capture_output=True,
            text=True,
            check=False,
        )

        if history.stdout.strip().lower() == "enabled":
            raise RuntimeError("AWS CLI history enabled")

        directory = Path(sys.argv[1])

        db = json.loads((directory / "rds.json").read_text())
        identity = json.loads((directory / "identity.json").read_text())

        admin_arn = (
            directory / "master-secret-arn.txt"
        ).read_text().strip()

        app_arn = identity["secret_arn"]

        assert admin_arn != app_arn

        host = db["address"]
        port = db["port"]

        assert db["database_name"] == "users_posts"
        assert port == 5432
        assert db["publicly_accessible"] is False

        stage = "existing application secret verification"

        current = read_secret(app_arn)

        if current.get("database_url") != "NOT_CONFIGURED":
            url = urlsplit(current["database_url"])

            assert url.hostname == host
            assert url.port == port
            assert url.username == "meeps_app"
            assert url.path == "/users_posts"
            assert parse_qs(url.query)["sslmode"] == ["verify-full"]

            print("APPLICATION_SECRET_ALREADY_INITIALIZED")
            print("Proceed to CSI validation without rotating credentials.")
            return

        stage = "administrator credential retrieval"

        admin = read_secret(admin_arn)

        assert admin["username"] == "meeps_admin"

        password = secrets.token_urlsafe(36)

        payload = json.dumps({
            "host": host,
            "port": port,
            "admin": admin,
            "app_password": password,
        })

        stage = "database bootstrap"

        result = subprocess.run(
            [
                "kubectl", "exec", "-i",
                "-n", "meeps-dev",
                "meeps-db-bootstrap",
                "--", "python", "-c", REMOTE,
            ],
            input=payload,
            capture_output=True,
            text=True,
            check=False,
        )

        if result.returncode:
            # Only allow the explicitly sanitized diagnostic message.
            for line in result.stderr.splitlines():
                if line.startswith("BOOTSTRAP_FAILED:"):
                    print(line, file=sys.stderr)

            raise RuntimeError("Database bootstrap failed")

        for marker in [
            "DATABASE_ROLE_INITIALIZATION_PASSED",
            "VERIFIED_TLS_CONNECTION_PASSED",
            "MIGRATION_PERMISSION_PROBE_PASSED",
        ]:
            assert marker in result.stdout.splitlines()
            print(marker)

        stage = "application secret storage"

        query = urlencode({
            "sslmode": "verify-full",
            "sslrootcert": "/mnt/rds-ca/eu-west-2-bundle.pem",
        })

        url = (
            f"postgresql://meeps_app:{quote(password, safe='')}"
            f"@{host}:{port}/users_posts?{query}"
        )

        secret = json.dumps({
            "database_url": url,
        })

        aws(
            "secretsmanager", "put-secret-value",
            "--secret-id", app_arn,
            "--secret-string", "file:///dev/stdin",
            "--output", "json",
            payload=secret,
        )

        print("APPLICATION_SECRET_STORED")
        print("DATABASE_CREDENTIAL_BOOTSTRAP_PASSED")

    except Exception as exc:
        print(
            f"STOP: {stage} ({type(exc).__name__})",
            file=sys.stderr,
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
