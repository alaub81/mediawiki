FROM mediawiki:1.47.2
ENV DEBIAN_FRONTEND=noninteractive

ENV MW_INSTALL_EXTENSIONS="Lockdown Description2 RelatedArticles MobileFrontend CirrusSearch Elastica HitCounters TopTenPages \
 intersection WikiSEO WandaScore WikiCategoryTagCloud CookieConsent ExternalData"
ENV MW_INSTALL_SKINS=""
# ENV MW_EXTRA_EXTENSIONS="${MW_INSTALL_EXTENSIONS} RottenLinks WikiCategoryTagCloud CookieConsent DynamicPageList"
ENV MW_EXTRA_EXTENSIONS="Lockdown Description2 RelatedArticles MobileFrontend CirrusSearch Elastica HitCounters TopTenPages \
  DynamicPageList WikiSEO WikiCategoryTagCloud CookieConsent RottenLinks ExternalData"
ENV MW_EXTRA_SKINS="${MW_INSTALL_SKINS}"

COPY mediawiki-rewrites.conf /etc/apache2/conf-available/mediawiki-rewrites.conf
COPY memcachephp-proxy.conf /etc/apache2/conf-available/memcachephp-proxy.conf
COPY --chown=www-data:www-data favicon /var/www/html/favicon/

RUN apt-get update \
  && apt-get install -y --no-install-recommends \
  unzip \
  clamdscan \
  netcat-traditional \
  poppler-utils \
  ghostscript \
  imagemagick \
  && apt-get clean \
  && rm -rf /var/lib/apt/lists/* \
  && a2enmod headers proxy proxy_http \
  && a2enconf mediawiki-rewrites memcachephp-proxy

COPY extensions.sources /usr/local/share/mediawiki-extensions.sources
COPY --chmod=0755 install-extensions.sh /usr/local/bin/install-extensions.sh

# Set a new value when rebuilding floating release branches; CI supplies its run ID.
ARG MW_EXTENSION_REFRESH=0
RUN set -eux; \
  echo "Extension refresh: $MW_EXTENSION_REFRESH"; \
  install-extensions.sh /usr/local/share/mediawiki-extensions.sources /var/www/html/extensions \
    /usr/local/share/mediawiki-extension-commits $MW_INSTALL_EXTENSIONS Wanda RottenLinks; \
  BR="${MW_BRANCH:-REL${MEDIAWIKI_MAJOR_VERSION%%.*}_${MEDIAWIKI_MAJOR_VERSION#*.}}"; \
  for skin in $MW_INSTALL_SKINS; do \
    git clone --depth=1 --single-branch --branch "$BR" \
      "https://github.com/wikimedia/mediawiki-skins-${skin}.git" "/var/www/html/skins/$skin"; \
  done; \
  find /var/www/html/extensions -name .git -type d -prune -exec rm -rf {} +; \
  find /var/www/html/skins -name .git -type d -prune -exec rm -rf {} +; \
  chown -R www-data:www-data /var/www/html/extensions; \
  chown -R www-data:www-data /var/www/html/skins

# Download Supercronic for the target architecture
ARG TARGETARCH
RUN curl -fsSLo /usr/local/bin/supercronic \
  "https://github.com/aptible/supercronic/releases/download/v0.2.52/supercronic-linux-${TARGETARCH}" \
  && chmod +x /usr/local/bin/supercronic

COPY --chmod=0755 mediawiki-entrypoint.sh /usr/local/bin/mediawiki-entrypoint.sh
COPY --chmod=0755 generate-sitemap.sh /usr/local/bin/generate-sitemap.sh
COPY --chmod=0755 generate-rottenlinks.sh /usr/local/bin/generate-rottenlinks.sh
COPY --chmod=0755 mw-default-setup.sh /usr/local/bin/mw-default-setup.sh
COPY --chmod=0755 generate-opensearch-index.sh /usr/local/bin/generate-opensearch-index.sh
COPY --chmod=0755 update-cirrussearch-index.sh /usr/local/bin/update-cirrussearch-index.sh
COPY migrate-opensearch.php /usr/local/share/mediawiki/migrate-opensearch.php
COPY --chmod=0755 migrate-opensearch-indexes.sh /usr/local/bin/migrate-opensearch-indexes.sh

# Get Composer Binary from official image
COPY --from=composer:2 /usr/bin/composer /usr/bin/composer

# Install production PHP dependencies for extensions installed from Git.
RUN set -eux; \
    for extension in CirrusSearch Elastica ExternalData; do \
      if [ -f "/var/www/html/extensions/$extension/composer.json" ]; then \
        composer install --working-dir="/var/www/html/extensions/$extension" \
          --no-dev --no-interaction --prefer-dist; \
      fi; \
    done

# Allow authenticated RelatedArticles API requests on private wikis.
COPY patches/relatedarticles-private-wiki.patch /tmp/relatedarticles-private-wiki.patch
# Wanda: UTF-8-safe truncation of the LLM context (OpenAI HTTP 400 with umlauts).
COPY patches/wanda-utf8-truncation.patch /tmp/wanda-utf8-truncation.patch
# Wanda: configurable number of pages in the chat context (local feature, needs the patch above).
COPY patches/wanda-context-pages.patch /tmp/wanda-context-pages.patch
# Wanda: current Codex name of the fullscreen icon (console errors, empty maximize button).
COPY patches/wanda-codex-fullscreen-icon.patch /tmp/wanda-codex-fullscreen-icon.patch
# Backport semantic snippet escaping while retaining CirrusSearch REL1_47.
COPY patches/cirrussearch-semantic-escaping.patch /tmp/cirrussearch-semantic-escaping.patch

RUN set -eux; \
    apt-get update; \
    apt-get install -y --no-install-recommends patch; \
    : > /usr/local/share/mediawiki-upstream-patches; \
    apply_patch() { \
      patch_file="$1"; \
      if patch --batch --forward --dry-run -p1 -d /var/www/html < "$patch_file"; then \
        patch --batch --forward -p1 -d /var/www/html < "$patch_file"; \
      elif patch --batch --reverse --dry-run -p1 -d /var/www/html < "$patch_file"; then \
        echo "Already applied upstream: $patch_file"; \
        basename "$patch_file" >> /usr/local/share/mediawiki-upstream-patches; \
      else \
        echo "ERROR: patch conflicts with upstream source: $patch_file" >&2; \
        return 1; \
      fi; \
      rm -f "$patch_file"; \
    }; \
    apply_patch /tmp/relatedarticles-private-wiki.patch; \
    apply_patch /tmp/wanda-utf8-truncation.patch; \
    apply_patch /tmp/wanda-context-pages.patch; \
    apply_patch /tmp/wanda-codex-fullscreen-icon.patch; \
    apply_patch /tmp/cirrussearch-semantic-escaping.patch; \
    php maintenance/checkComposerLockUpToDate.php; \
    apt-get purge -y --auto-remove patch; \
    apt-get clean; \
    rm -rf /var/lib/apt/lists/*

# Apache serves behind the configured public URL; its internal default needs a name.
RUN printf '%s\n' 'ServerName localhost' > /etc/apache2/conf-available/server-name.conf \
  && a2enconf server-name

ENTRYPOINT ["/usr/local/bin/mediawiki-entrypoint.sh"]
CMD ["apache2-foreground"]
