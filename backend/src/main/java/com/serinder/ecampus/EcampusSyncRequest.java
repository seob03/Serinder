package com.serinder.ecampus;

import com.fasterxml.jackson.annotation.JsonCreator;
import com.fasterxml.jackson.annotation.JsonProperty;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Size;

public final class EcampusSyncRequest {
    @NotBlank(message = "Student ID is required")
    @Size(max = 32, message = "Student ID must be 32 characters or fewer")
    private final String studentId;

    @NotBlank(message = "Password is required")
    @Size(max = 256, message = "Password must be 256 characters or fewer")
    private final String password;

    @JsonCreator
    public EcampusSyncRequest(
            @JsonProperty("studentId") String studentId,
            @JsonProperty("password") String password) {
        this.studentId = studentId;
        this.password = password;
    }

    public String getStudentId() {
        return studentId;
    }

    public String getPassword() {
        return password;
    }
}
