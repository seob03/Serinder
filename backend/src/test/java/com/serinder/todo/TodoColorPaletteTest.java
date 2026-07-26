package com.serinder.todo;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.serinder.common.RequestValidationException;
import org.junit.jupiter.api.Test;

class TodoColorPaletteTest {
    @Test
    void normalizesAnyValidSixDigitHexColorWithoutRequiringItInTheUserPalette() {
        assertThat(TodoColorPalette.require("#a1b2c3")).isEqualTo("#A1B2C3");
        assertThat(TodoColorPalette.require("#123456")).isEqualTo("#123456");
    }

    @Test
    void rejectsMalformedHexColors() {
        assertThatThrownBy(() -> TodoColorPalette.require("#12345"))
                .isInstanceOf(RequestValidationException.class);
    }
}
