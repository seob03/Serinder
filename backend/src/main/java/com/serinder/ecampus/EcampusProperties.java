package com.serinder.ecampus;

import java.net.URI;
import java.time.Duration;
import org.springframework.boot.context.properties.ConfigurationProperties;

@ConfigurationProperties("serinder.ecampus")
public record EcampusProperties(
        URI portalLoginPageUrl,
        URI portalLoginActionUrl,
        String portalRedirectUrl,
        URI portalReferer,
        URI ssoUrl,
        URI exportUrl,
        URI dashboardUrl,
        Duration connectTimeout,
        Duration requestTimeout,
        int maxHtmlResponseBytes) {}
