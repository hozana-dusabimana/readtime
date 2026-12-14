package com.readytime.service;

import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

/** UT-16 (plan) and UT-21 (added during execution, error guessing): PBKDF2 hashing. */
class AuthServiceHashingTest {

    @Test
    @DisplayName("UT-16 hashPassword/checkPassword: salted, right=true, wrong=false, bad stored values=false")
    void ut16_hashing() {
        String h1 = AuthService.hashPassword("Passw0rd!23");
        String h2 = AuthService.hashPassword("Passw0rd!23");
        assertNotEquals(h1, h2, "random salt gives two different stored values");
        assertTrue(h1.matches("[A-Za-z0-9+/=]+:[A-Za-z0-9+/=]+"), "stored as salt:hash");
        assertFalse(h1.contains("Passw0rd!23"));
        assertTrue(AuthService.checkPassword("Passw0rd!23", h1));
        assertFalse(AuthService.checkPassword("passw0rd!23", h1));
        assertFalse(AuthService.checkPassword("Passw0rd!23", null));
        assertFalse(AuthService.checkPassword("Passw0rd!23", "abc"));
    }

    @Test
    @DisplayName("UT-21 checkPassword: damaged stored values ('abc:', ':', 'not base64:x') give false, never an exception")
    void ut21_damagedStoredHash() {
        assertFalse(assertDoesNotThrow(() -> AuthService.checkPassword("Passw0rd!23", "abc:")));
        assertFalse(assertDoesNotThrow(() -> AuthService.checkPassword("Passw0rd!23", ":")));
        assertFalse(assertDoesNotThrow(() -> AuthService.checkPassword("Passw0rd!23", "not base64!:x")));
    }
}
