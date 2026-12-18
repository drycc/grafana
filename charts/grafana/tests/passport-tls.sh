#!/usr/bin/env bash
# Render gate for the platform TLS wiring in the Grafana chart.
#
# Grafana and its OAuth2 proxy call Passport's external hostname. With the
# self-signed issuer they must trust the platform certificate (both Go and the
# Python proxy honor SSL_CERT_FILE); the ACME issuer is publicly trusted and
# needs no injection. The Passport URL and Grafana root URL are https in both
# modes.
set -euo pipefail

chart_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
workdir="$(mktemp -d)"
trap 'rm -rf "$workdir"' EXIT
cp -R "$chart_dir" "$workdir/grafana"

helm dependency build "$workdir/grafana" > /dev/null

render() {
  helm template test "$workdir/grafana" \
    --set global.platformDomain=example.test "$@"
}

default_render="$(render --set global.certificateIssuer=selfSigned)"

grep -q 'value: https://drycc-passport.example.test' <<<"$default_render" \
  || { echo "DRYCC_PASSPORT_URL must be https in self-signed mode" >&2; exit 1; }
grep -q 'value: https://drycc-grafana.example.test' <<<"$default_render" \
  || { echo "GF_SERVER_ROOT_URL must be https in self-signed mode" >&2; exit 1; }
grep -q 'name: SSL_CERT_FILE' <<<"$default_render" \
  || { echo "missing SSL_CERT_FILE for Grafana and its OAuth2 proxy" >&2; exit 1; }
grep -q 'value: /ca-bundle/drycc-ca.crt' <<<"$default_render" \
  || { echo "SSL_CERT_FILE must point at the merged bundle" >&2; exit 1; }
grep -q 'name: drycc-grafana-ca-bundle' <<<"$default_render" \
  || { echo "missing the CA bundle init container" >&2; exit 1; }
grep -q 'secretName: drycc-tls' <<<"$default_render" \
  || { echo "missing the drycc-tls certificate secret volume" >&2; exit 1; }
grep -q 'cat /etc/ssl/certs/ca-certificates.crt /certs/tls.crt' <<<"$default_render" \
  || { echo "the CA init container must merge the system bundle with the platform certificate" >&2; exit 1; }

cronjob_render="$(helm template test "$workdir/grafana" \
  --set global.platformDomain=example.test \
  --set global.certificateIssuer=selfSigned \
  --show-only templates/grafana-cronjob-daily.yaml)"
grep -q 'name: SSL_CERT_FILE' <<<"$cronjob_render" \
  || { echo "the token-refresher CronJob must trust the platform certificate" >&2; exit 1; }
grep -q 'name: drycc-grafana-ca-bundle' <<<"$cronjob_render" \
  || { echo "the token-refresher CronJob is missing the CA init container" >&2; exit 1; }
grep -q 'mountPath: /ca-bundle' <<<"$cronjob_render" \
  || { echo "the token-refresher CronJob is missing the CA mount" >&2; exit 1; }
grep -q 'secretName: drycc-tls' <<<"$cronjob_render" \
  || { echo "the token-refresher CronJob is missing the certificate volume" >&2; exit 1; }

acme_render="$(render --set global.certificateIssuer=acme)"

grep -q 'value: https://drycc-passport.example.test' <<<"$acme_render" \
  || { echo "DRYCC_PASSPORT_URL must be https in ACME mode" >&2; exit 1; }
grep -q 'value: https://drycc-grafana.example.test' <<<"$acme_render" \
  || { echo "GF_SERVER_ROOT_URL must be https in ACME mode" >&2; exit 1; }
if grep -q 'SSL_CERT_FILE' <<<"$acme_render"; then
  echo "ACME mode must not inject a CA bundle" >&2
  exit 1
fi
if grep -q 'secretName: drycc-tls' <<<"$acme_render"; then
  echo "ACME mode must not mount the platform certificate" >&2
  exit 1
fi

echo "grafana passport TLS render gate passed"