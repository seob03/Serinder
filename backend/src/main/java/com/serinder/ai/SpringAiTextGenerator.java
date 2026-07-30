package com.serinder.ai;

import org.springframework.ai.chat.client.ChatClient;
import org.springframework.beans.factory.ObjectProvider;
import org.springframework.stereotype.Component;

@Component
final class SpringAiTextGenerator implements AiTextGenerator {
    private final ObjectProvider<ChatClient.Builder> builders;

    SpringAiTextGenerator(ObjectProvider<ChatClient.Builder> builders) {
        this.builders = builders;
    }

    @Override
    public String generate(String systemInstruction, String userPrompt) {
        ChatClient.Builder builder = builders.getIfAvailable();
        if (builder == null) {
            throw new IllegalStateException("RAG_CHAT_MODEL_UNAVAILABLE");
        }
        return builder.build()
                .prompt()
                .system(systemInstruction)
                .user(userPrompt)
                .call()
                .content();
    }
}
