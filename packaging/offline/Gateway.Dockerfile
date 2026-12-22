ARG NGINX=nginx:alpine
FROM ${NGINX}
COPY --chown=nginx:nginx portal/ /usr/share/nginx/html/portal/
COPY gateway.conf /etc/nginx/templates/default.conf.template
COPY listeners/ /etc/alds/listeners/
