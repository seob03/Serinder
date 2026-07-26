package com.serinder.todo;

import com.serinder.common.RequestValidationException;
import java.util.Locale;

public final class TodoColorPalette {
    public static final String DEFAULT = "#2563EB";

    private TodoColorPalette() {}

    public static String require(String color) {
        String normalized = color == null ? DEFAULT : color.toUpperCase(Locale.ROOT);
        if (!normalized.matches("^#[0-9A-F]{6}$")) {
            throw new RequestValidationException("VALIDATION_ERROR", "color must be a six-digit hex color");
        }
        return normalized;
    }
}
