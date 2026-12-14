package com.readytime.service;

import com.readytime.AppException;
import com.readytime.model.Role;
import com.readytime.model.User;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.*;

/** UT-17: role and ownership checks (testing plan section 4.3). */
class AccessTest {

    static final User CLIENT = new User(10, "Client A", "client@readytime.com", Role.CLIENT, null, 0, false, true);
    static final User PROVIDER_A = new User(20, "Provider A", "provider@readytime.com", Role.PROVIDER, 1, 0, false, true);
    static final User PROVIDER_B = new User(21, "Provider B", "providerb@test.rw", Role.PROVIDER, 2, 0, false, true);

    static int status(Runnable r) {
        return assertThrows(AppException.class, r::run).getStatus();
    }

    @Test
    @DisplayName("UT-17 Access: client as admin/provider 403, provider manages self ok, other provider 403, null 404, client target 404")
    void ut17_access() {
        assertEquals(403, status(() -> Access.requireRole(CLIENT, Role.SYSTEM_ADMIN, Role.PROVIDER)));
        assertDoesNotThrow(() -> Access.requireRole(CLIENT, Role.CLIENT));
        assertDoesNotThrow(() -> Access.requireCanManageProvider(PROVIDER_A, PROVIDER_A));
        assertEquals(403, status(() -> Access.requireCanManageProvider(PROVIDER_B, PROVIDER_A)));
        assertEquals(404, status(() -> Access.requireCanManageProvider(PROVIDER_A, null)));
        assertEquals(404, status(() -> Access.requireCanManageProvider(PROVIDER_A, CLIENT)));
    }
}
