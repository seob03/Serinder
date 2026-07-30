package com.serinder.ecampus;

import static org.assertj.core.api.Assertions.assertThat;

import java.net.URI;
import java.time.Duration;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.springframework.boot.context.properties.bind.Bindable;
import org.springframework.boot.context.properties.bind.Binder;
import org.springframework.boot.context.properties.source.MapConfigurationPropertySource;

class EcampusPropertiesTest {
    @Test
    void bindsExternalEndpointsAndTimeouts() {
        Map<String, Object> values = Map.of(
                "serinder.ecampus.portal-login-page-url", "https://portal.example/login",
                "serinder.ecampus.portal-login-action-url", "https://portal.example/action",
                "serinder.ecampus.portal-redirect-url", "https://portal.example/home",
                "serinder.ecampus.portal-referer", "https://portal.example/login",
                "serinder.ecampus.sso-url", "https://ecampus.example/sso",
                "serinder.ecampus.export-url", "https://ecampus.example/export",
                "serinder.ecampus.connect-timeout", "3s",
                "serinder.ecampus.request-timeout", "12s");
        Binder binder = new Binder(new MapConfigurationPropertySource(values));

        EcampusProperties properties = binder.bind(
                        "serinder.ecampus", Bindable.of(EcampusProperties.class))
                .orElseThrow(() -> new AssertionError("eCampus properties were not bound"));

        assertThat(properties.portalLoginPageUrl())
                .isEqualTo(URI.create("https://portal.example/login"));
        assertThat(properties.portalLoginActionUrl())
                .isEqualTo(URI.create("https://portal.example/action"));
        assertThat(properties.portalRedirectUrl())
                .isEqualTo("https://portal.example/home");
        assertThat(properties.ssoUrl())
                .isEqualTo(URI.create("https://ecampus.example/sso"));
        assertThat(properties.exportUrl())
                .isEqualTo(URI.create("https://ecampus.example/export"));
        assertThat(properties.connectTimeout()).isEqualTo(Duration.ofSeconds(3));
        assertThat(properties.requestTimeout()).isEqualTo(Duration.ofSeconds(12));
    }
}
