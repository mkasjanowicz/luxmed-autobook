"""Contract and booking-safety tests. All responses are synthetic; no live account."""
import base64
import json
import unittest
from datetime import datetime
from urllib.parse import parse_qs

import httpx

from app.providers.base import (
    AuthSession, AuthenticationRequired, BookingPolicyRejected, BookingUncertain, MFARequired,
    ProviderError, RateLimited, SchemaChanged, SlotUnavailable,
)
from app.providers.luxmed import LuxmedProvider, _dt


SERVICES = [{"id": 1, "name": "Konsultacje", "type": 1, "children": [
    {"id": 7409, "name": "Internista", "type": 0, "children": [], "isTelemedicine": False},
    {"id": 13764, "name": "Internista - konsultacja telefoniczna", "type": 0, "children": [], "isTelemedicine": True},
    {"id": 333, "name": "Internista - wideokonsultacja", "type": 0, "children": [], "isTelemedicine": True},
    {"id": 999, "name": "Konsultacja zdalna", "type": 0, "children": [], "isTelemedicine": True},
    {"id": 444, "name": "Konsultacja psychiatryczna - wideo (kolejna wizyta)", "type": 0, "children": [], "isTelemedicine": True},
    {"id": 555, "name": "Wideodermatoskopia zmian skórnych", "type": 0, "children": [], "isTelemedicine": False},
]}]


def term(phone=False, starts="2099-12-10T16:30:00", ends="2099-12-10T16:45:00"):
    return {"clinic": "Warszawa — Centrum", "clinicId": 301, "clinicGroupId": 30,
            "dateTimeFrom": starts, "dateTimeTo": ends,
            "doctor": {"id": 92, "academicTitle": "lek.", "firstName": "Anna", "lastName": "Testowa"},
            "isTelemedicine": phone, "isAdditional": False, "isImpediment": False,
            "impedimentText": "", "roomId": 100, "scheduleId": 9000,
            "serviceId": 13764 if phone else 7409}


def locked(price=0, **updates):
    data = {"hasErrors": False, "hasWarnings": False, "errors": [], "warnings": [], "value": {
        "temporaryReservationId": 400, "changeTermAvailable": False, "conflictedVisit": None,
        "relatedVisits": [], "valuations": [{"price": price, "isReferralRequired": False,
        "requireReferralForPP": False, "valuationType": 1, "contractId": 80, "payerId": 90}]}}
    data["value"].update(updates)
    return data


def session():
    return AuthSession("jwt-test", metadata={"mobile_access_token": "mobile-test", "auth_method": "mobile", "cookies": {"SessionCookie": "session-a"}})


def slot(phone=False, **kwargs):
    service = SERVICES[0]["children"][1 if phone else 0]
    return LuxmedProvider._slot(term(phone=phone, **kwargs), {"isPreparationRequired": False, "preparationItems": []},
                               {"id": str(service["id"]), "name": service["name"], "mode": "phone" if phone else "in_person"})


class LuxmedContractTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.clients = []

    async def asyncTearDown(self):
        for client in self.clients:
            await client.aclose()

    def provider(self, handler):
        client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        self.clients.append(client)
        return LuxmedProvider(client, min_request_interval_seconds=0)

    async def test_mobile_login_bootstrap_and_no_password_persistence(self):
        calls = []
        token = "x." + base64.urlsafe_b64encode(json.dumps({"sub": "patient-1", "exp": 4102444800}).encode()).decode().rstrip("=") + ".y"
        def handler(req):
            calls.append(req)
            if req.url.path.endswith("/token"):
                form = parse_qs(req.content.decode())
                self.assertEqual(form["username"], ["user-test"])
                self.assertEqual(form["password"], ["never-store-this"])
                return httpx.Response(200, json={"access_token": "oauth-1", "refresh_token": "refresh-1", "expires_in": 600},
                                      headers={"Set-Cookie": "SessionCookie=mobile-session; Path=/"})
            if req.url.path.endswith("/LogInToApp"):
                self.assertEqual(req.headers["Authorization"], "oauth-1")
                return httpx.Response(302, headers={"Location": "/PatientPortal/NewPortal/Page/Reservation", "Set-Cookie": f"Authorization-Token={token}; Path=/"})
            if req.url.path.endswith("/Reservation"):
                return httpx.Response(200, text="<html></html>")
            self.assertEqual(req.headers["authorization-token"], f"Bearer {token}")
            return httpx.Response(200, json=SERVICES)
        provider = self.provider(handler)
        result = await provider.login("user-test", "never-store-this")
        self.assertEqual(result.patient_id, "patient-1")
        self.assertEqual(result.metadata["mobile_access_token"], "oauth-1")
        self.assertNotIn("never-store-this", repr(result.__dict__))
        self.assertEqual(len(calls), 4)

    async def test_mfa_is_explicit_and_never_automatically_retried(self):
        calls = []
        def handler(req):
            calls.append(req)
            return httpx.Response(200, json={"requiresMfa": True, "challengeId": "redacted"})
        with self.assertRaises(MFARequired):
            await self.provider(handler).login("example", "secret")
        self.assertEqual(len(calls), 1)

    async def test_imported_mobile_token_binds_to_its_own_portal_account(self):
        token = "x." + base64.urlsafe_b64encode(json.dumps({"sub": "mobile-owner"}).encode()).decode().rstrip("=") + ".y"
        calls = []
        def handler(req):
            calls.append(req)
            if req.url.path.endswith("/LogInToApp"):
                self.assertEqual(req.headers["Authorization"], "oauth-import")
                self.assertNotIn("Cookie", req.headers)
                return httpx.Response(200, json={"token": token})
            if req.url.path.endswith("/Reservation"):
                return httpx.Response(200, text="<html></html>")
            self.assertEqual(req.headers["authorization-token"], f"Bearer {token}")
            return httpx.Response(200, json=SERVICES)
        imported = AuthSession("other-person-jwt", patient_id="other-patient", metadata={
            "mobile_access_token": "oauth-import", "cookies": {"SessionCookie": "other-person-cookie"}})
        result = await self.provider(handler).validate_session(imported)
        self.assertEqual(result.patient_id, "mobile-owner")
        self.assertEqual(result.access_token, token)
        self.assertEqual(len(calls), 3)

    async def test_refresh_replaces_stale_jwt_and_revalidates_identity(self):
        new_token = "x." + base64.urlsafe_b64encode(json.dumps({"sub": "new-identity"}).encode()).decode().rstrip("=") + ".y"
        old = session()
        old.patient_id = "old-identity"
        old.refresh_token = "refresh-old"
        old.metadata["client_id"] = "stable-client"
        old.metadata["cookies"]["Authorization-Token"] = "expired-jwt"
        def handler(req):
            if req.url.path.endswith("/token"):
                values = parse_qs(req.content.decode())
                self.assertEqual(values["grant_type"], ["refresh_token"])
                self.assertEqual(values["client_id"], ["stable-client"])
                return httpx.Response(200, json={"access_token": "new-mobile", "refresh_token": "new-refresh", "expires_in": 600})
            if req.url.path.endswith("/LogInToApp"):
                self.assertNotIn("expired-jwt", req.headers.get("Cookie", ""))
                return httpx.Response(200, json={"token": new_token})
            if req.url.path.endswith("/Reservation"):
                return httpx.Response(200, text="<html></html>")
            self.assertEqual(req.headers["authorization-token"], f"Bearer {new_token}")
            return httpx.Response(200, json=SERVICES)
        result = await self.provider(handler).refresh(old)
        self.assertEqual(result.patient_id, "new-identity")
        self.assertEqual(result.refresh_token, "new-refresh")

    async def test_invalid_credentials_do_not_fall_back_to_other_login(self):
        calls = []
        def handler(req):
            calls.append(req)
            return httpx.Response(400, json={"error": "invalid_grant", "error_description": "secret detail"})
        with self.assertRaises(AuthenticationRequired) as error:
            await self.provider(handler).login("example", "secret")
        self.assertNotIn("secret detail", str(error.exception))
        self.assertEqual(len(calls), 1)

    async def test_distinct_phone_and_video_services(self):
        def handler(req):
            return httpx.Response(200, json=SERVICES if req.url.path.endswith("serviceVariantsGroups") else [{"id": 1, "name": "Warszawa"}])
        catalog = await self.provider(handler).catalogs(session(), mode="phone")
        self.assertEqual([x["id"] for x in catalog["services"]], ["13764"])
        video = await self.provider(handler).catalogs(session(), mode="video")
        self.assertEqual(sorted(x["id"] for x in video["services"]), ["333", "444"])
        stationary = await self.provider(handler).catalogs(session(), mode="in_person")
        self.assertEqual(sorted(x["id"] for x in stationary["services"]), ["555", "7409"])

    async def test_cookie_and_auth_isolation_between_accounts(self):
        calls = []
        def handler(req):
            calls.append(req)
            return httpx.Response(200, json=SERVICES, headers={"Set-Cookie": "ServerCookie=user-one; Path=/"})
        provider = self.provider(handler)
        await provider.validate_session(session())
        await provider.validate_session(AuthSession("different-token"))
        self.assertEqual(calls[0].headers["Cookie"], "SessionCookie=session-a")
        self.assertNotIn("Cookie", calls[1].headers)
        self.assertEqual(calls[1].headers["authorization-token"], "Bearer different-token")

    async def test_phone_search_filters_wrong_clinic_and_preserves_aware_time(self):
        params = []
        wrong = term(phone=True); wrong["clinicGroupId"] = 31
        good = term(phone=True, starts="2099-12-10T15:30:00Z", ends="2099-12-10T15:45:00Z")
        def handler(req):
            if req.url.path.endswith("serviceVariantsGroups"):
                return httpx.Response(200, json=SERVICES)
            params.append(req.url.params)
            return httpx.Response(200, json={"termsForService": {"serviceVariantId": 13764,
                "additionalData": {"isPreparationRequired": False, "preparationItems": []}, "termsForDays": [{"day": "2099-12-10T00:00:00", "terms": [good, wrong]}]}})
        result = await self.provider(handler).search(session(), {"city_id": "1", "service_id": "13764", "mode": "phone", "facility_ids": ["30"]}, "2099-12-10", "2099-12-10")
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].mode, "phone")
        self.assertEqual(result[0].starts_at, "2099-12-10T16:30:00+01:00")
        self.assertIsNone(result[0].price)
        self.assertEqual(params[0]["serviceVariantId"], "13764")
        self.assertEqual(params[0]["facilitiesIds"], "30")

    async def test_lazy_loaded_second_day_is_actually_fetched(self):
        calls = []
        def handler(req):
            calls.append(req.url.path)
            if req.url.path.endswith("serviceVariantsGroups"):
                return httpx.Response(200, json=SERVICES)
            if req.url.path.endswith("oneDayTerms"):
                self.assertEqual(req.url.params["searchDateFrom"], "2099-12-10")
                return httpx.Response(200, json={"termsForDay": {"day": "2099-12-10T00:00:00", "terms": [term()]}})
            return httpx.Response(200, json={"termsForService": {"additionalData": {"isPreparationRequired": False, "preparationItems": []}, "termsForDays": [], "termsInfoForDays": [
                {"day": "2099-12-10T00:00:00", "termsCounter": {"termsNumber": 1}}]}})
        result = await self.provider(handler).search(session(), {"city_id": "1", "service_id": "7409", "mode": "in_person"}, "2099-12-09", "2099-12-10")
        self.assertEqual(len(result), 1)
        self.assertEqual(len(calls), 3)

    async def test_mismatched_phone_service_is_rejected(self):
        provider = self.provider(lambda req: httpx.Response(200, json=SERVICES))
        with self.assertRaises(ProviderError):
            await provider.search(session(), {"city_id": "1", "service_id": "7409", "mode": "phone"}, "2099-12-10", "2099-12-10")

    async def test_rate_limit_preserves_retry_after(self):
        provider = self.provider(lambda req: httpx.Response(429, headers={"Retry-After": "172800"}))
        with self.assertRaises(RateLimited) as error:
            await provider.validate_session(session())
        self.assertEqual(error.exception.retry_after, 172800)

    async def test_free_telephone_booking_preserves_xsrf_and_winter_offset(self):
        calls = []
        def handler(req):
            calls.append(req)
            if req.url.path.endswith("getforgerytoken"):
                return httpx.Response(200, json={"token": "xsrf-test"}, headers={"Set-Cookie": "__RequestVerificationToken=cookie-test; Path=/"})
            self.assertEqual(req.headers["xsrf-token"], "xsrf-test")
            self.assertIn("__RequestVerificationToken=cookie-test", req.headers["Cookie"])
            body = json.loads(req.content)
            self.assertEqual(body["date"], "2099-12-10T15:30:00.000Z")
            self.assertEqual(body["timeFrom"], "16:30")
            if req.url.path.endswith("lockterm"):
                self.assertIs(body["isTelemedicine"], True)
                return httpx.Response(200, json=locked())
            self.assertEqual(body["temporaryReservationId"], 400)
            self.assertEqual(body["valuation"]["price"], 0)
            self.assertNotIn("phone", body)
            return httpx.Response(200, json={"hasErrors": False, "value": {"reservationId": 1234}})
        result = await self.provider(handler).book(session(), slot(phone=True))
        self.assertEqual(result.appointment_id, "1234")
        self.assertEqual(result.price, "0.00")
        self.assertEqual(len(calls), 3)

    async def test_paid_valuation_cannot_be_confirmed_under_zero_policy(self):
        await self.assert_rejected_before_confirm(locked(250))

    async def test_unknown_price_is_not_treated_as_free(self):
        await self.assert_rejected_before_confirm(locked(None))

    async def test_referral_requirement_is_not_silently_accepted(self):
        await self.assert_rejected_before_confirm(locked(valuations=[{"price": 0, "isReferralRequired": True, "requireReferralForPP": True}]))

    async def test_existing_related_visit_is_never_changed_or_canceled(self):
        await self.assert_rejected_before_confirm(locked(changeTermAvailable=True, relatedVisits=[{"reservationId": 888}]))

    async def assert_rejected_before_confirm(self, response):
        calls = []
        def handler(req):
            calls.append(req.url.path)
            if req.url.path.endswith("getforgerytoken"):
                return httpx.Response(200, json={"token": "x"})
            if req.url.path.endswith("lockterm"):
                return httpx.Response(200, json=response)
            self.assertTrue(req.url.path.endswith("releaseterm"))
            return httpx.Response(200, json={})
        with self.assertRaises(BookingPolicyRejected):
            await self.provider(handler).book(session(), slot())
        self.assertFalse(any(path.endswith("/confirm") for path in calls))
        self.assertTrue(calls[-1].endswith("releaseterm"))

    async def test_temporary_hold_release_429_still_stops_the_account(self):
        def handler(req):
            if req.url.path.endswith("getforgerytoken"):
                return httpx.Response(200, json={"token": "x"})
            if req.url.path.endswith("lockterm"):
                return httpx.Response(200, json=locked(500))
            self.assertTrue(req.url.path.endswith("releaseterm"))
            return httpx.Response(429, headers={"Retry-After": "1800"})
        with self.assertRaises(RateLimited) as error:
            await self.provider(handler).book(session(), slot())
        self.assertEqual(error.exception.retry_after, 1800)

    async def test_explicit_paid_ceiling_selects_cheapest_eligible_valuation(self):
        def handler(req):
            if req.url.path.endswith("getforgerytoken"):
                return httpx.Response(200, json={"token": "x"})
            if req.url.path.endswith("lockterm"):
                return httpx.Response(200, json=locked(100))
            self.assertEqual(json.loads(req.content)["valuation"]["price"], 100)
            return httpx.Response(200, json={"hasErrors": False, "value": {"reservationId": 1}})
        result = await self.provider(handler).book(session(), slot(), package_only=False, max_price="150.00")
        self.assertEqual(result.price, "100.00")

    async def test_confirmation_timeout_is_uncertain_with_no_retry_or_release(self):
        calls = []
        def handler(req):
            calls.append(req.url.path)
            if req.url.path.endswith("getforgerytoken"):
                return httpx.Response(200, json={"token": "x"})
            if req.url.path.endswith("lockterm"):
                return httpx.Response(200, json=locked())
            raise httpx.ReadTimeout("sensitive response could be here", request=req)
        with self.assertRaises(BookingUncertain) as error:
            await self.provider(handler).book(session(), slot())
        self.assertEqual(len(calls), 3)
        self.assertTrue(calls[-1].endswith("/confirm"))
        self.assertNotIn("sensitive", str(error.exception))

    async def test_rate_limit_during_confirm_preserves_uncertainty_and_cooldown(self):
        calls = []
        def handler(req):
            calls.append(req.url.path)
            if req.url.path.endswith("getforgerytoken"):
                return httpx.Response(200, json={"token": "x"})
            if req.url.path.endswith("lockterm"):
                return httpx.Response(200, json=locked())
            return httpx.Response(429, headers={"Retry-After": "2700"})
        with self.assertRaises(BookingUncertain) as error:
            await self.provider(handler).book(session(), slot())
        self.assertEqual(error.exception.retry_after, 2700)
        self.assertEqual(len(calls), 3)

    async def test_invalid_confirmation_ids_do_not_count_as_success(self):
        for invalid in (False, True, 0, "0", {"id": 4}, [4]):
            with self.subTest(reservation_id=invalid):
                def handler(req):
                    if req.url.path.endswith("getforgerytoken"):
                        return httpx.Response(200, json={"token": "x"})
                    if req.url.path.endswith("lockterm"):
                        return httpx.Response(200, json=locked())
                    return httpx.Response(200, json={"hasErrors": False, "value": {"reservationId": invalid}})
                with self.assertRaises(BookingUncertain):
                    await self.provider(handler).book(session(), slot())

    async def test_events_support_bounded_candidate_window(self):
        def handler(req):
            self.assertEqual(req.url.params["filter.filterDateFrom"], "2099-12-09T00:00:00+0100")
            self.assertEqual(req.url.params["filter.filterDateTo"], "2099-12-11T23:59:59+0100")
            return httpx.Response(200, json={"IsEndOfList": True, "Events": []})
        await self.provider(handler).appointments(session(), date_from="2099-12-09", date_to="2099-12-11")

    def test_missing_preparation_and_impediment_flags_are_not_false(self):
        with self.assertRaises(SchemaChanged):
            LuxmedProvider._slot(term(), {}, {"id": "7409", "name": "Internista", "mode": "in_person"})
        missing = term()
        del missing["isImpediment"]
        with self.assertRaises(SchemaChanged):
            LuxmedProvider._slot(missing, {"isPreparationRequired": False, "preparationItems": []},
                                 {"id": "7409", "name": "Internista", "mode": "in_person"})

    async def test_success_without_reservation_id_is_uncertain(self):
        def handler(req):
            if req.url.path.endswith("getforgerytoken"):
                return httpx.Response(200, json={"token": "x"})
            if req.url.path.endswith("lockterm"):
                return httpx.Response(200, json=locked())
            return httpx.Response(200, json={"hasErrors": False, "value": {}})
        with self.assertRaises(BookingUncertain):
            await self.provider(handler).book(session(), slot())

    async def test_remote_events_skip_canceled_and_keep_actual_clinic_id(self):
        def handler(req):
            self.assertEqual(req.headers["Authorization"], "Bearer mobile-test")
            return httpx.Response(200, json={"IsEndOfList": True, "Events": [
                {"Status": "Cancelled", "EventId": 1},
                {"Status": "Reserved", "EventId": 2, "Date": "2099-12-10T16:30:00+01:00", "DateTo": "2099-12-10T16:45:00+01:00",
                 "Clinic": {"Id": 301, "Name": "Centrum"}, "Doctor": {"Id": 92, "Name": "Anna", "Lastname": "Testowa"}, "Title": "Internista", "EventType": "Visit"}]})
        result = await self.provider(handler).appointments(session())
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0].id, "2")
        self.assertEqual(result[0].facility_id, "301")
        self.assertEqual(result[0].service_id, "")

    async def test_incomplete_event_history_cannot_be_used_as_complete(self):
        provider = self.provider(lambda req: httpx.Response(200, json={"IsEndOfList": False, "Events": []}))
        with self.assertRaises(SchemaChanged):
            await provider.appointments(session())

    async def test_web_only_session_cannot_fake_mobile_events(self):
        def handler(req):
            self.fail("No request should be sent without mobile token")
        with self.assertRaises(AuthenticationRequired):
            await self.provider(handler).appointments(AuthSession("web-only"))

    async def test_account_claim_cannot_be_supplied_by_caller(self):
        provider = self.provider(lambda req: httpx.Response(200, json=SERVICES))
        verified = await provider.validate_session(AuthSession("opaque-token", patient_id="attacker-picked-id"))
        self.assertIsNone(verified.patient_id)

    def test_timezone_keeps_existing_offset_and_rejects_dst_ambiguity(self):
        self.assertEqual(_dt("2031-07-04T15:00:00Z").isoformat(), "2031-07-04T17:00:00+02:00")
        self.assertEqual(_dt("2031-12-04T15:00:00Z").isoformat(), "2031-12-04T16:00:00+01:00")
        with self.assertRaises(SchemaChanged):
            _dt("2026-10-25T02:30:00")
        with self.assertRaises(SchemaChanged):
            _dt("2026-03-29T02:30:00")


if __name__ == "__main__":
    unittest.main()
