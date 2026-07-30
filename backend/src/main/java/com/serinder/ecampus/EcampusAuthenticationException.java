package com.serinder.ecampus;

public class EcampusAuthenticationException extends RuntimeException {
    private final String code;

    public EcampusAuthenticationException(String code) {
        super(code);
        this.code = code;
    }

    public String getCode() {
        return code;
    }

    public boolean isInvalidCredentials() {
        return "ECAMPUS_INVALID_CREDENTIALS".equals(code);
    }
}
