package com.serinder.ecampus.rag;

public class EcampusCourseDiscoveryException extends RuntimeException {
    private final String code;

    public EcampusCourseDiscoveryException(String code) {
        super(code);
        this.code = code;
    }

    public EcampusCourseDiscoveryException(String code, Throwable cause) {
        super(code, cause);
        this.code = code;
    }

    public String getCode() {
        return code;
    }
}
