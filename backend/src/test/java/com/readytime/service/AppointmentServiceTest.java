package com.readytime.service;

import com.readytime.AppException;
import com.readytime.TimeProvider;
import com.readytime.model.*;
import com.readytime.repository.*;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.DisplayName;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.function.Executable;

import java.math.BigDecimal;
import java.time.*;
import java.util.List;

import static org.junit.jupiter.api.Assertions.*;
import static org.mockito.ArgumentMatchers.*;
import static org.mockito.Mockito.*;

/**
 * UT-12, UT-18, UT-19, UT-20: AppointmentService rules with mocked repositories
 * and a fixed clock (Monday 14 December 2026, 10:00 Africa/Kigali).
 */
class AppointmentServiceTest {

    static final LocalDateTime NOW = LocalDateTime.of(2026, 12, 14, 10, 0);
    static final LocalDateTime TOMORROW_9 = LocalDateTime.of(2026, 12, 15, 9, 0);

    static final User CLIENT = new User(10, "Client B", "clientb@test.rw", Role.CLIENT, null, 0, false, true);
    static final User BLOCKED_CLIENT = new User(10, "Client B", "clientb@test.rw", Role.CLIENT, null, 3, true, true);
    static final User PROVIDER = new User(20, "Dr. Eric Provider", "provider@readytime.com", Role.PROVIDER, 1, 0, false, true);
    static final User DISABLED_PROVIDER = new User(20, "Dr. Eric Provider", "provider@readytime.com", Role.PROVIDER, 1, 0, false, false);
    static final Service CONSULTATION = new Service(5, 20, "Dr. Eric Provider", "General Consultation", 30,
            new BigDecimal("15000"), true);
    static final Business CLINIC = new Business(1, "ReadyTime Demo Clinic", "KG 7 Ave, Kigali", true);
    static final Business SUSPENDED_CLINIC = new Business(1, "ReadyTime Demo Clinic", "KG 7 Ave, Kigali", false);

    UserRepository users;
    BusinessRepository businesses;
    ServiceRepository services;
    WorkingHourRepository hours;
    AppointmentRepository appointments;
    AppointmentService service;

    @BeforeEach
    void setUp() {
        users = mock(UserRepository.class);
        businesses = mock(BusinessRepository.class);
        services = mock(ServiceRepository.class);
        hours = mock(WorkingHourRepository.class);
        appointments = mock(AppointmentRepository.class);
        TimeProvider clock = new TimeProvider(Clock.fixed(NOW.atZone(TimeProvider.ZONE).toInstant(), TimeProvider.ZONE));
        service = new AppointmentService(clock, users, businesses, services, hours, appointments);

        // a bookable world: client not blocked, provider active in an active business, Mon-Fri hours
        when(users.lockById(10)).thenReturn(CLIENT);
        when(users.lockById(20)).thenReturn(PROVIDER);
        when(users.findById(20)).thenReturn(PROVIDER);
        when(businesses.findById(1)).thenReturn(CLINIC);
        when(services.findById(5)).thenReturn(CONSULTATION);
        when(hours.findByProvider(20)).thenReturn(SlotCalculatorTest.demoWeek());
        when(appointments.countActiveForClient(eq(10), any())).thenReturn(0);
        when(appointments.hasOverlap(anyInt(), any(), any(), anyInt())).thenReturn(false);
        when(appointments.insert(anyInt(), anyInt(), anyInt(), any(), any())).thenReturn(99);
        when(appointments.findById(99)).thenReturn(appointment(99, TOMORROW_9, AppointmentStatus.BOOKED));
    }

    static Appointment appointment(int id, LocalDateTime start, AppointmentStatus status) {
        return new Appointment(id, 10, "Client B", 20, "Dr. Eric Provider", 5, "General Consultation",
                start, start.plusMinutes(30), status);
    }

    static AppException refused(int status, String messageStart, Executable call) {
        AppException e = assertThrows(AppException.class, call);
        assertEquals(status, e.getStatus(), e.getMessage());
        assertTrue(e.getMessage().startsWith(messageStart), "message was: " + e.getMessage());
        return e;
    }

    void assertNothingInserted() {
        verify(appointments, never()).insert(anyInt(), anyInt(), anyInt(), any(), any());
    }

    @Test
    @DisplayName("UT-12 isBeforeCutoff: start 14:00, now 11:00 / 12:00:00 / 12:00:01 / 14:30 -> true, true, false, false")
    void ut12_cutoff() {
        LocalDateTime start = LocalDateTime.of(2026, 12, 14, 14, 0);
        assertTrue(AppointmentService.isBeforeCutoff(start, LocalDateTime.of(2026, 12, 14, 11, 0)));
        assertTrue(AppointmentService.isBeforeCutoff(start, LocalDateTime.of(2026, 12, 14, 12, 0, 0)));
        assertFalse(AppointmentService.isBeforeCutoff(start, LocalDateTime.of(2026, 12, 14, 12, 0, 1)));
        assertFalse(AppointmentService.isBeforeCutoff(start, LocalDateTime.of(2026, 12, 14, 14, 30)));
    }

    @Nested
    @DisplayName("UT-18 book(): paths P1 to P7")
    class Ut18Book {

        @Test
        @DisplayName("P1 provider calls book -> 403, nothing inserted")
        void p1_wrongRole() {
            refused(403, "You are not allowed to do this.", () -> service.book(PROVIDER, 5, TOMORROW_9));
            assertNothingInserted();
        }

        @Test
        @DisplayName("P2 blocked client -> 403 blocked message, nothing inserted")
        void p2_blocked() {
            when(users.lockById(10)).thenReturn(BLOCKED_CLIENT);
            refused(403, "You are blocked from booking", () -> service.book(CLIENT, 5, TOMORROW_9));
            assertNothingInserted();
        }

        @Test
        @DisplayName("P3 provider disabled or business suspended -> 409 not taking bookings")
        void p3_notBookable() {
            when(users.lockById(20)).thenReturn(DISABLED_PROVIDER);
            refused(409, "This provider is not taking bookings right now.", () -> service.book(CLIENT, 5, TOMORROW_9));
            when(users.lockById(20)).thenReturn(PROVIDER);
            when(businesses.findById(1)).thenReturn(SUSPENDED_CLINIC);
            refused(409, "This provider is not taking bookings right now.", () -> service.book(CLIENT, 5, TOMORROW_9));
            assertNothingInserted();
        }

        @Test
        @DisplayName("P4 slot in the past -> 400 (other slot cases in UT-20)")
        void p4_invalidSlot() {
            refused(400, "The appointment time must be in the future.",
                    () -> service.book(CLIENT, 5, NOW.minusDays(1)));
            assertNothingInserted();
        }

        @Test
        @DisplayName("P5 client already has 2 active -> 409 two-active message")
        void p5_twoActive() {
            when(appointments.countActiveForClient(eq(10), any())).thenReturn(2);
            refused(409, "You already have 2 active appointments. Cancel one or wait until it is over.",
                    () -> service.book(CLIENT, 5, TOMORROW_9));
            assertNothingInserted();
        }

        @Test
        @DisplayName("P5 boundary: 1 active appointment still allows booking")
        void p5_oneActiveAllowed() {
            when(appointments.countActiveForClient(eq(10), any())).thenReturn(1);
            assertEquals(AppointmentStatus.BOOKED, service.book(CLIENT, 5, TOMORROW_9).status());
        }

        @Test
        @DisplayName("P6 overlap found -> 409 already booked")
        void p6_overlap() {
            when(appointments.hasOverlap(anyInt(), any(), any(), anyInt())).thenReturn(true);
            refused(409, "This time slot is already booked.", () -> service.book(CLIENT, 5, TOMORROW_9));
            assertNothingInserted();
        }

        @Test
        @DisplayName("P7 all checks pass -> insert once with end = start + 30 min, status BOOKED")
        void p7_success() {
            Appointment a = service.book(CLIENT, 5, TOMORROW_9);
            assertEquals(AppointmentStatus.BOOKED, a.status());
            verify(appointments, times(1)).insert(10, 20, 5, TOMORROW_9, TOMORROW_9.plusMinutes(30));
        }
    }

    @Nested
    @DisplayName("UT-19 markStatus()")
    class Ut19MarkStatus {

        final LocalDateTime start = NOW;   // appointment starting exactly now

        @Test
        @DisplayName("new status BOOKED -> 400")
        void bookedNotAllowed() {
            refused(400, "Status must be COMPLETED or NO_SHOW.",
                    () -> service.markStatus(PROVIDER, 7, AppointmentStatus.BOOKED));
        }

        @Test
        @DisplayName("NO_SHOW one minute before start -> 409")
        void beforeStart() {
            when(appointments.findById(7)).thenReturn(appointment(7, NOW.plusMinutes(1), AppointmentStatus.BOOKED));
            refused(409, "You can only mark an appointment after its start time.",
                    () -> service.markStatus(PROVIDER, 7, AppointmentStatus.NO_SHOW));
            verify(users, never()).addNoShow(anyInt());
        }

        @Test
        @DisplayName("NO_SHOW exactly at start -> accepted, addNoShow called once")
        void noShowAtStart() {
            when(appointments.findById(7)).thenReturn(appointment(7, start, AppointmentStatus.BOOKED));
            service.markStatus(PROVIDER, 7, AppointmentStatus.NO_SHOW);
            verify(appointments).updateStatus(7, AppointmentStatus.NO_SHOW);
            verify(users, times(1)).addNoShow(10);
        }

        @Test
        @DisplayName("COMPLETED after start -> accepted, addNoShow not called")
        void completedAfterStart() {
            when(appointments.findById(7)).thenReturn(appointment(7, NOW.minusMinutes(30), AppointmentStatus.BOOKED));
            service.markStatus(PROVIDER, 7, AppointmentStatus.COMPLETED);
            verify(appointments).updateStatus(7, AppointmentStatus.COMPLETED);
            verify(users, never()).addNoShow(anyInt());
        }

        @Test
        @DisplayName("NO_SHOW on a CANCELLED appointment -> 409 only BOOKED")
        void notBooked() {
            when(appointments.findById(7)).thenReturn(appointment(7, NOW.minusHours(1), AppointmentStatus.CANCELLED));
            refused(409, "Only BOOKED appointments can be changed",
                    () -> service.markStatus(PROVIDER, 7, AppointmentStatus.NO_SHOW));
        }
    }

    static final User OTHER_CLIENT = new User(11, "Client C", "clientc@test.rw", Role.CLIENT, null, 0, false, true);
    static final User ADMIN = new User(1, "System Admin", "admin@readytime.com", Role.SYSTEM_ADMIN, null, 0, false, true);

    @Nested
    @DisplayName("UT-22 cancel() and reschedule(): who may change what, and when (added during execution)")
    class Ut22CancelReschedule {

        final LocalDateTime farStart = LocalDateTime.of(2026, 12, 16, 9, 0);   // 2 days ahead
        final LocalDateTime soonStart = NOW.plusMinutes(90);                    // 11:30 today, inside the 2 h cutoff

        @Test
        @DisplayName("client cancels own appointment 2 days ahead -> CANCELLED")
        void clientCancelsOwn() {
            when(appointments.findById(7)).thenReturn(appointment(7, farStart, AppointmentStatus.BOOKED));
            service.cancel(CLIENT, 7);
            verify(appointments).updateStatus(7, AppointmentStatus.CANCELLED);
        }

        @Test
        @DisplayName("client cancels 90 min before start -> 409 cutoff message")
        void clientInsideCutoff() {
            when(appointments.findById(7)).thenReturn(appointment(7, soonStart, AppointmentStatus.BOOKED));
            refused(409, "Appointments can only be cancelled at least 2 hours before they start.",
                    () -> service.cancel(CLIENT, 7));
            refused(409, "Appointments can only be rescheduled at least 2 hours before they start.",
                    () -> service.reschedule(CLIENT, 7, farStart));
            verify(appointments, never()).updateStatus(anyInt(), any());
        }

        @Test
        @DisplayName("provider cancels 90 min before start -> allowed (no cutoff for providers)")
        void providerInsideCutoff() {
            when(appointments.findById(7)).thenReturn(appointment(7, soonStart, AppointmentStatus.BOOKED));
            service.cancel(PROVIDER, 7);
            verify(appointments).updateStatus(7, AppointmentStatus.CANCELLED);
        }

        @Test
        @DisplayName("another client or the admin changes the appointment -> 403")
        void notOwner() {
            when(appointments.findById(7)).thenReturn(appointment(7, farStart, AppointmentStatus.BOOKED));
            refused(403, "You are not allowed to change this appointment.", () -> service.cancel(OTHER_CLIENT, 7));
            refused(403, "You are not allowed to change this appointment.", () -> service.cancel(ADMIN, 7));
        }

        @Test
        @DisplayName("client reschedules to another free slot -> times updated, own id excluded from overlap check")
        void reschedule() {
            when(appointments.findById(7)).thenReturn(appointment(7, farStart, AppointmentStatus.BOOKED));
            service.reschedule(CLIENT, 7, farStart.plusHours(1));
            verify(appointments).hasOverlap(20, farStart.plusHours(1), farStart.plusHours(1).plusMinutes(30), 7);
            verify(appointments).updateTimes(7, farStart.plusHours(1), farStart.plusHours(1).plusMinutes(30));
        }

        @Test
        @DisplayName("reschedule onto a taken slot -> 409 already booked")
        void rescheduleTaken() {
            when(appointments.findById(7)).thenReturn(appointment(7, farStart, AppointmentStatus.BOOKED));
            when(appointments.hasOverlap(anyInt(), any(), any(), anyInt())).thenReturn(true);
            refused(409, "This time slot is already booked.", () -> service.reschedule(CLIENT, 7, farStart.plusHours(1)));
            verify(appointments, never()).updateTimes(anyInt(), any(), any());
        }
    }

    @Nested
    @DisplayName("UT-24 reschedule() while the provider is not bookable -> 409 (regression test for DF-03)")
    class Ut24RescheduleNotBookable {

        final LocalDateTime farStart = LocalDateTime.of(2026, 12, 16, 9, 0);

        @Test
        @DisplayName("business suspended after the booking -> 409, times not changed")
        void businessSuspended() {
            when(appointments.findById(7)).thenReturn(appointment(7, farStart, AppointmentStatus.BOOKED));
            when(businesses.findById(1)).thenReturn(SUSPENDED_CLINIC);
            refused(409, "This provider is not taking bookings right now.",
                    () -> service.reschedule(CLIENT, 7, farStart.plusHours(1)));
            verify(appointments, never()).updateTimes(anyInt(), any(), any());
        }

        @Test
        @DisplayName("provider account disabled after the booking -> 409, times not changed")
        void providerDisabled() {
            when(appointments.findById(7)).thenReturn(appointment(7, farStart, AppointmentStatus.BOOKED));
            when(users.lockById(20)).thenReturn(DISABLED_PROVIDER);
            refused(409, "This provider is not taking bookings right now.",
                    () -> service.reschedule(CLIENT, 7, farStart.plusHours(1)));
            verify(appointments, never()).updateTimes(anyInt(), any(), any());
        }

        @Test
        @DisplayName("cancel is still allowed while the business is suspended")
        void cancelStillAllowed() {
            when(appointments.findById(7)).thenReturn(appointment(7, farStart, AppointmentStatus.BOOKED));
            when(businesses.findById(1)).thenReturn(SUSPENDED_CLINIC);
            service.cancel(CLIENT, 7);
            verify(appointments).updateStatus(7, AppointmentStatus.CANCELLED);
        }
    }

    @Nested
    @DisplayName("UT-23 guard and exception paths (added during execution)")
    class Ut23Guards {

        @Test
        @DisplayName("missing start time -> 400; unknown or inactive service -> 404; unknown appointment -> 404")
        void guards() {
            refused(400, "Start time is required.", () -> service.book(CLIENT, 5, null));
            refused(404, "Service not found.", () -> service.book(CLIENT, 404, TOMORROW_9));
            when(services.findById(6)).thenReturn(new Service(6, 20, "Dr. Eric Provider", "Old service", 30,
                    BigDecimal.ONE, false));
            refused(404, "Service not found.", () -> service.book(CLIENT, 6, TOMORROW_9));
            refused(404, "Appointment not found.", () -> service.cancel(CLIENT, 12345));
        }

        @Test
        @DisplayName("provider without a business, or whose business row is missing -> 409 not taking bookings")
        void providerWithoutBusiness() {
            when(users.lockById(20)).thenReturn(new User(20, "P", "p@test.rw", Role.PROVIDER, null, 0, false, true));
            refused(409, "This provider is not taking bookings right now.", () -> service.book(CLIENT, 5, TOMORROW_9));
            when(users.lockById(20)).thenReturn(PROVIDER);
            when(businesses.findById(1)).thenReturn(null);
            refused(409, "This provider is not taking bookings right now.", () -> service.book(CLIENT, 5, TOMORROW_9));
        }

        @Test
        @DisplayName("seconds are dropped from the start time (09:00:30 is booked as 09:00)")
        void secondsDropped() {
            service.book(CLIENT, 5, TOMORROW_9.plusSeconds(30));
            verify(appointments).insert(10, 20, 5, TOMORROW_9, TOMORROW_9.plusMinutes(30));
        }

        @Test
        @DisplayName("free slots: date beyond 30 days or yesterday -> empty list, no hours read")
        void freeSlotsOutOfRange() {
            assertTrue(service.getFreeSlots(5, NOW.toLocalDate().plusDays(31)).isEmpty());
            assertTrue(service.getFreeSlots(5, NOW.toLocalDate().minusDays(1)).isEmpty());
            verify(hours, never()).findByProvider(anyInt());
            // today after 10:00, 30 min: 10:30, 11:00, 11:30 + 13:00 ... 16:30 = 3 + 8
            assertEquals(11, service.getFreeSlots(5, NOW.toLocalDate()).size());
        }
    }

    @Nested
    @DisplayName("UT-20 slot validity through book()")
    class Ut20SlotValidity {

        @Test
        @DisplayName("start = now -> 400 future message")
        void startNow() {
            refused(400, "The appointment time must be in the future.", () -> service.book(CLIENT, 5, NOW));
        }

        @Test
        @DisplayName("today + 31 days -> 400 at most 30 days ahead; today + 30 accepted")
        void thirtyDays() {
            refused(400, "You can book at most 30 days ahead.",
                    () -> service.book(CLIENT, 5, LocalDateTime.of(2027, 1, 14, 9, 0)));
            // today + 30 = Wednesday 13 January 2027, a working day
            assertDoesNotThrow(() -> service.book(CLIENT, 5, LocalDateTime.of(2027, 1, 13, 9, 0)));
        }

        @Test
        @DisplayName("08:10 for a 30-min service (off the grid) -> 400 not a valid slot")
        void offGrid() {
            refused(400, "This is not a valid slot in the provider's working hours.",
                    () -> service.book(CLIENT, 5, LocalDateTime.of(2026, 12, 15, 8, 10)));
        }

        @Test
        @DisplayName("12:00 (lunch break) -> 400 not a valid slot")
        void inBreak() {
            refused(400, "This is not a valid slot in the provider's working hours.",
                    () -> service.book(CLIENT, 5, LocalDateTime.of(2026, 12, 15, 12, 0)));
        }
    }
}
