package com.serinder.ecampus;

public class EcampusHttpException extends RuntimeException {
    public EcampusHttpException(String errorCode) {
        super(errorCode);
    }

    public EcampusHttpException(String errorCode, Throwable cause) {
        super(errorCode, cause);
    }
}
