# RDS TLS bundles

Use `configmap-stockholm.yaml` for the confirmed Stockholm destination. It
creates `meeps-rds-ca` in `meeps-dev` and mounts the bundle at
`/mnt/rds-ca/eu-north-1-bundle.pem`. Keep `sslmode=verify-full` in the database URL.

The regional bundle was reused from the existing private migration artifacts.
All three CA certificates identify Amazon RDS eu-north-1; their validity dates
were checked with OpenSSL on 2 December 2026. The bundle contains no private keys.
The official refresh URL is the
[Stockholm RDS CA bundle](https://truststore.pki.rds.amazonaws.com/eu-north-1/eu-north-1-bundle.pem).

After refreshing, regenerate the ConfigMap from the same bundle and verify the
CA subjects and expiry before deployment. The London bundle and `configmap.yaml`
are retained as legacy references for the original environment. Both regional
ConfigMaps define `meeps-rds-ca` in `meeps-dev`; select one region's definition
instead of applying both. Workload renaming does not change this ConfigMap name.
