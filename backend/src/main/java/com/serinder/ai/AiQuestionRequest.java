package com.serinder.ai;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public record AiQuestionRequest(
        @NotBlank @Size(max = 1_000) String question) {}
