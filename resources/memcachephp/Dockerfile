FROM php:8.6-apache

COPY memcache.php /var/www/html/index.php

# Provide an internal default without changing request Host headers or proxy URLs.
RUN printf '%s\n' 'ServerName localhost' > /etc/apache2/conf-available/server-name.conf \
  && a2enconf server-name
