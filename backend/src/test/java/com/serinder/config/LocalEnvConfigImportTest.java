package com.serinder.config;

import static org.assertj.core.api.Assertions.assertThat;

import java.io.IOException;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.boot.env.YamlPropertySourceLoader;
import org.springframework.core.env.PropertySource;
import org.springframework.core.io.ClassPathResource;

class LocalEnvConfigImportTest {
    @Test
    void applicationConfigImportsOptionalLocalEnvFiles() throws IOException {
        List<PropertySource<?>> sources = new YamlPropertySourceLoader().load(
                "application", new ClassPathResource("application.yml"));

        assertThat(sources).hasSize(1);
        PropertySource<?> application = sources.get(0);
        assertThat(application.getProperty("spring.config.import[0]"))
                .isEqualTo("optional:file:.env[.properties]");
        assertThat(application.getProperty("spring.config.import[1]"))
                .isEqualTo("optional:file:../.env[.properties]");
        assertThat(application.getProperty(
                        "spring.ai.openai.embedding.options.model"))
                .isEqualTo("${OPENAI_EMBEDDING_MODEL}");
        assertThat(application.getProperty("spring.ai.openai.chat.options.model"))
                .isEqualTo("${OPENAI_CHAT_MODEL}");
        assertThat(application.getProperty(
                        "spring.ai.openai.chat.options.reasoning-effort"))
                .isEqualTo("${OPENAI_CHAT_REASONING_EFFORT}");
    }
}
