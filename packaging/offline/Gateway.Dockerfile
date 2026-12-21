ARG NGINX=nginx:alpine
FROM ${NGINX}
COPY clinical/ /usr/share/nginx/html/clinical/
COPY gateway.conf /etc/nginx/templates/default.conf.template
