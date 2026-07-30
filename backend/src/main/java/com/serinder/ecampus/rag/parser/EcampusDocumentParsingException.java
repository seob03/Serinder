package com.serinder.ecampus.rag.parser;

public class EcampusDocumentParsingException extends RuntimeException {
    private final String reasonCode;

    public EcampusDocumentParsingException(String reasonCode) {
        super(reasonCode);
        this.reasonCode = reasonCode;
    }

    public String getReasonCode() {
        return reasonCode;
    }
}
