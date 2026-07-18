package com.serinder.todo;

import com.serinder.common.RequestValidationException;
import java.util.Locale;
import java.util.Set;

public final class TodoColorPalette {
    public static final String DEFAULT = "#2563EB";

    public static final Set<String> VALUES = Set.of(
            "#2563EB", "#7C3AED", "#DB2777", "#DC2626",
            "#EA580C", "#CA8A04", "#16A34A", "#0891B2");

    private TodoColorPalette() {}

    public static String require(String color) {
        String normalized = color == null ? DEFAULT : color.toUpperCase(Locale.ROOT);
        if (!VALUES.contains(normalized)) {
            throw new RequestValidationException("VALIDATION_ERROR", "color must be from the todo palette");
        }
        return normalized;
    }
}
