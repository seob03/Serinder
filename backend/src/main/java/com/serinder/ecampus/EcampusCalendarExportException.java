package com.serinder.ecampus;

public class EcampusCalendarExportException extends RuntimeException {
    private final String code;

    public EcampusCalendarExportException(String code) {
        super(code);
        this.code = code;
    }

    public String getCode() {
        return code;
    }
}
