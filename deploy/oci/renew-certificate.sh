#!/bin/sh
set -eu
docker run --rm \
  -v /home/ubuntu/cqapp/deploy/nginx/conf.d/ntt-acme:/var/www/acme \
  -v /home/ubuntu/cqapp/deploy/nginx/ssl/solution-studio:/etc/letsencrypt \
  certbot/certbot@sha256:c5698da859429ccee0fcc299a8000368198222d1f9e789ab6e388b491e8ce06d \
  renew --cert-name ntt-api.80-225-212-72.sslip.io --quiet
docker exec cqapp-nginx-1 nginx -t
docker exec cqapp-nginx-1 nginx -s reload
