package com.readytime.service;

import com.readytime.AppException;
import com.readytime.model.Role;
import com.readytime.model.User;
import com.readytime.repository.ReportRepository;
import com.readytime.repository.ReportRepository.Row;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Test;

import java.math.BigDecimal;
import java.time.LocalDate;
import java.time.LocalDateTime;
import java.util.List;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.any;
import static org.mockito.Mockito.*;

/** UT-14 and UT-15: report figures and report period (testing plan section 4.3). */
class ReportServiceTest {

    static final User ADMIN = new User(1, "System Admin", "admin@readytime.com", Role.SYSTEM_ADMIN, null, 0, false, true);
    static final User PROVIDER = new User(20, "Dr. Eric Provider", "provider@readytime.com", Role.PROVIDER, 1, 0, false, true);
    static final User CLIENT = new User(10, "Client A", "client@readytime.com", Role.CLIENT, null, 0, false, true);

    static Row row(String status, String price) {
        LocalDateTime t = LocalDateTime.of(2026, 12, 1, 9, 0);
        return new Row(1, t, t.plusMinutes(30), status, "Client A", 20, "Dr. Eric Provider",
                "ReadyTime Demo Clinic", "General Consultation", new BigDecimal(price));
    }

    @Test
    @DisplayName("UT-14 summarise: (a) mixed statuses (b) empty list (c) 2 no-shows + 1 completed")
    void ut14_summarise() {
        var a = ReportService.summarise("All", List.of(row("BOOKED", "10000"), row("COMPLETED", "10000"),
                row("COMPLETED", "5000"), row("CANCELLED", "10000"), row("NO_SHOW", "10000")));
        assertEquals(5, a.total());
        assertEquals(1, a.booked());
        assertEquals(2, a.completed());
        assertEquals(1, a.cancelled());
        assertEquals(1, a.noShow());
        assertEquals(0, new BigDecimal("15000").compareTo(a.revenue()), "revenue of completed visits only");
        assertEquals(33.3, a.noShowRate());

        var b = assertDoesNotThrow(() -> ReportService.summarise("All", List.of()));
        assertEquals(0, b.total());
        assertEquals(0.0, b.noShowRate());
        assertEquals(0, BigDecimal.ZERO.compareTo(b.revenue()));

        var c = ReportService.summarise("All", List.of(row("NO_SHOW", "1"), row("NO_SHOW", "1"), row("COMPLETED", "1")));
        assertEquals(66.7, c.noShowRate());
    }

    @Test
    @DisplayName("UT-15 appointmentReport: end before start 400, 366 days accepted, 367 days 400, client 403")
    void ut15_reportRange() {
        ReportRepository repo = mock(ReportRepository.class);
        when(repo.findRows(any(), any(), any())).thenReturn(List.of());
        ReportService service = new ReportService(repo);

        AppException before = assertThrows(AppException.class,
                () -> service.appointmentReport(ADMIN, LocalDate.of(2026, 12, 10), LocalDate.of(2026, 12, 9)));
        assertEquals(400, before.getStatus());

        assertDoesNotThrow(() -> service.appointmentReport(ADMIN, LocalDate.of(2026, 1, 1), LocalDate.of(2027, 1, 1)));

        AppException tooLong = assertThrows(AppException.class,
                () -> service.appointmentReport(ADMIN, LocalDate.of(2026, 1, 1), LocalDate.of(2027, 1, 2)));
        assertEquals(400, tooLong.getStatus());
        assertEquals("A report can cover at most 366 days.", tooLong.getMessage());

        AppException client = assertThrows(AppException.class,
                () -> service.appointmentReport(CLIENT, LocalDate.of(2026, 12, 1), LocalDate.of(2026, 12, 7)));
        assertEquals(403, client.getStatus());

        // provider reports are restricted to the provider's own id, admin reports are not
        service.appointmentReport(PROVIDER, LocalDate.of(2026, 12, 1), LocalDate.of(2026, 12, 7));
        verify(repo).findRows(LocalDate.of(2026, 12, 1).atStartOfDay(), LocalDate.of(2026, 12, 8).atStartOfDay(), 20);
    }
}
