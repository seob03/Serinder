package com.serinder.auth;

import java.util.UUID;

public record CurrentUserResponse(UUID id, String email) {}
