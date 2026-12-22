listen 8080 ssl;
ssl_certificate /etc/alds/tls/fullchain.pem;
ssl_certificate_key /etc/alds/tls/server.key;
ssl_protocols TLSv1.2 TLSv1.3;
