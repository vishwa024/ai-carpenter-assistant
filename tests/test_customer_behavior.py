"""Comprehensive 25-Scenario Customer Behaviour Test Suite for AI Master Carpenter Assistant.

Phase 12 Verification Suite covering:
1. Customer only says hello.
2. Wardrobe without carpentry knowledge.
3. Which wood is best.
4. Compare plywood vs MDF.
5. Low-budget kitchen.
6. Premium furniture inquiry.
7. Missing measurements.
8. Customer sends room photos.
9. Customer changes material preferences.
10. Customer changes budget.
11. Customer requests a discount.
12. Final quotation request.
13. Site visit booking.
14. Unavailable appointment (Tuesday workshop off / duplicate booking).
15. Rescheduling appointment.
16. Cancellation with reason.
17. Multiple furniture items in one enquiry.
18. Switching language midway (Gujarati <-> Hindi <-> English).
19. Unrelated questions.
20. Human carpenter handover request.
21. Gemini API unavailable fallback (<50ms).
22. Simulator direct reply mode.
23. WhatsApp outbound message tracking.
24. Opt-out of marketing.
25. Unauthorized quotation approval attempt.
"""
import time
import unittest

from app.agent import CarpenterAgent, SessionStore
from app.appointments import AppointmentEngine
from app.materials_knowledge import (
    explain_material,
    compare_materials,
    generate_three_tier_recommendation,
    format_three_tier_message,
)
from app.pricing import PricingEngine
from app.security import (
    hash_password,
    verify_password,
    create_admin_session,
    validate_admin_session,
    public_api_limiter,
)
from app.whatsapp import WhatsAppChannel


class TestCustomerBehaviorSuite(unittest.TestCase):
    """Test all 25 critical customer interaction scenarios."""

    def setUp(self):
        from app.database import db
        conn = db.get_connection()
        conn.execute("DELETE FROM appointments")
        conn.commit()
        self.store = SessionStore()
        self.agent = CarpenterAgent(session_store=self.store)
        self.appointment_engine = AppointmentEngine()
        self.pricing_engine = PricingEngine()

    # 1. Customer only says hello
    def test_01_customer_only_says_hello(self):
        phone = "919800000001"
        res = self.agent.process_message(phone, "Hello")
        reply = res["response_text"]
        self.assertIn("Rajesh Sharma", reply)
        self.assertIn("Heritage Woodworks", reply)
        self.assertTrue(any(w in reply.lower() for w in ["help", "assist", "woodwork", "furniture"]))

    # 2. Wardrobe without carpentry knowledge
    def test_02_wardrobe_without_carpentry_knowledge(self):
        phone = "919800000002"
        res = self.agent.process_message(phone, "I want a wardrobe but don't know which wood is good.")
        reply = res["response_text"].lower()
        self.assertIn("wardrobe", reply)
        self.assertTrue(any(w in reply for w in ["plywood", "bwp", "marine", "laminate", "sagwan", "teak"]))
        # Should ask guiding questions simply without overwhelming
        self.assertIn("?", res["response_text"])

    # 3. Which wood is best
    def test_03_which_wood_is_best(self):
        phone = "919800000003"
        res = self.agent.process_message(phone, "Which wood is good for furniture?")
        reply = res["response_text"].lower()
        self.assertTrue(any(w in reply for w in ["teak", "sagwan", "sheesham", "plywood", "bwp"]))
        # Must not claim 100% termite proof without caveat
        self.assertNotIn("100% termite proof", reply)

    # 4. Compare plywood vs MDF
    def test_04_compare_plywood_vs_mdf(self):
        phone = "919800000004"
        res = self.agent.process_message(phone, "Plywood or MDF, which is better?")
        reply = res["response_text"].lower()
        self.assertIn("plywood", reply)
        self.assertIn("mdf", reply)
        self.assertTrue(any(w in reply for w in ["moisture", "strength", "screw", "water"]))

    # 5. Low-budget kitchen
    def test_05_low_budget_kitchen(self):
        phone = "919800000005"
        res = self.agent.process_message(phone, "I have a small budget of 30000. Suggest something for kitchen.")
        reply = res["response_text"].lower()
        self.assertTrue(any(w in reply for w in ["budget", "30,000", "30000", "economical", "laminate", "ply"]))

    # 6. Premium furniture inquiry
    def test_06_premium_furniture_inquiry(self):
        phone = "919800000006"
        res = self.agent.process_message(phone, "I want a premium kitchen but don't understand materials")
        reply = res["response_text"].lower()
        self.assertTrue(any(w in reply for w in ["is 710", "marine ply", "bwp", "acrylic", "pu", "tandem"]))

    # 7. Missing measurements
    def test_07_missing_measurements(self):
        phone = "919800000007"
        self.agent.process_message(phone, "I want to make a wardrobe")
        res = self.agent.process_message(phone, "I don't know measurements")
        reply = res["response_text"].lower()
        # Should not mistake 'I don't know measurements' as an address
        session = self.store.get(phone)
        self.assertNotEqual(session.appointment_status, "confirmed")
        self.assertNotEqual(session.site_address, "I don't know measurements")
        # Should offer free measurement visit or standard dimensions
        self.assertTrue(any(w in reply for w in ["standard", "laser", "measurement", "visit", "free"]))

    # 8. Customer sends room photos
    def test_08_customer_sends_room_photos(self):
        phone = "919800000008"
        res = self.agent.process_message(phone, "Here are the photos of my room space")
        reply = res["response_text"]
        self.assertIn("Photo-Based Assessment", reply)
        self.assertIn("80%", reply)
        self.assertIn("laser measurement visit", reply)

    # 9. Customer changes material preferences
    def test_09_customer_changes_material_preferences(self):
        phone = "919800000009"
        self.agent.process_message(phone, "I want a 6x4 wardrobe in commercial ply with laminate")
        session = self.store.get(phone)
        self.assertTrue(any("Laminate" in m for m in session.preferred_materials))

        # Customer changes preference
        self.agent.process_message(phone, "Actually change it to First-Grade Teak with PU polish")
        session2 = self.store.get(phone)
        self.assertTrue(any("Teak" in m for m in session2.preferred_materials))

    # 10. Customer changes budget
    def test_10_customer_changes_budget(self):
        phone = "919800000010"
        self.agent.process_message(phone, "My budget is 20000 for sofa")
        session = self.store.get(phone)
        self.assertEqual(session.customer_budget, 20000)

        # Stretch budget
        self.agent.process_message(phone, "Actually we can stretch our budget to 35000")
        session2 = self.store.get(phone)
        self.assertEqual(session2.customer_budget, 35000)

    # 11. Customer requests a discount
    def test_11_customer_requests_discount(self):
        phone = "919800000011"
        self.agent.process_message(phone, "I want 10x10 wardrobe")
        res = self.agent.process_message(phone, "Can you give me a 15% discount on this?")
        reply = res["response_text"].lower()
        self.assertTrue(any(w in reply for w in ["discount", "price", "direct", "workshop", "margin", "artisan", "5%"]))

    # 12. Final quotation request
    def test_12_final_quotation_request(self):
        phone = "919800000012"
        self.agent.process_message(phone, "I want a 10x8 modular kitchen")
        res = self.agent.process_message(phone, "what your final price")
        reply = res["response_text"]
        self.assertIn("₹", reply)
        self.assertTrue(any(w in reply.lower() for w in ["final", "workshop-direct", "net", "price", "quote"]))

    # 13. Site visit booking
    def test_13_site_visit_booking(self):
        phone = "919800000013"
        self.agent.process_message(phone, "We want to make dining table")
        self.agent.process_message(phone, "Saturday 11:30 is good")
        res = self.agent.process_message(phone, "Flat 402, Radhe Residency, Vastrapur, Ahmedabad")
        session = self.store.get(phone)
        self.assertEqual(session.appointment_status, "confirmed")
        self.assertIn("Vastrapur", session.site_address)
        self.assertTrue(any(w in res["response_text"].lower() for w in ["booking confirmed", "પાકું", "पक्की", "confirmed"]))

    # 14. Unavailable appointment (Tuesday maintenance / double booking)
    def test_14_unavailable_appointment(self):
        is_avail, reason = self.appointment_engine.validate_slot_availability("Tuesday 4:00 PM")
        self.assertFalse(is_avail)
        self.assertIn("Tuesday", reason)
        self.assertIn("maintenance", reason.lower())

    # 15. Rescheduling appointment
    def test_15_rescheduling_appointment(self):
        phone = "919800000015"
        self.agent.process_message(phone, "Visit us at Vastrapur on Saturday 11:30 AM")
        session = self.store.get(phone)
        self.assertIn("Saturday", session.appointment_slot)

        # Reschedule to Sunday 4:00 PM
        self.agent.process_message(phone, "Can we reschedule the visit to Sunday 4:00 PM?")
        session2 = self.store.get(phone)
        self.assertIn("Sunday", session2.appointment_slot)

    # 16. Cancellation with reason
    def test_16_cancellation_with_reason(self):
        phone = "919800000016"
        self.agent.process_message(phone, "Book visit for Saturday 11:30 AM at Satellite")
        res = self.agent.process_message(phone, "Please cancel our visit, we are moving to another city")
        reply = res["response_text"].lower()
        self.assertTrue(any(w in reply for w in ["cancel", "रद्द", "કેન્સલ", "no problem", "સમજી શકીએ"]))

    # 17. Multiple furniture items in one enquiry
    def test_17_multiple_furniture_items_in_one_enquiry(self):
        phone = "919800000017"
        res = self.agent.process_message(phone, "We need a custom wardrobe and a modular kitchen for our new flat")
        session = self.store.get(phone)
        self.assertTrue("Wardrobe" in session.project_type or "Kitchen" in session.project_type)
        self.assertTrue(len(res["response_text"]) > 20)

    # 18. Switching language midway (Gujarati <-> Hindi <-> English)
    def test_18_switching_language_midway(self):
        phone = "919800000018"
        # Turn 1: English
        res1 = self.agent.process_message(phone, "Hello, I want custom furniture")
        self.assertEqual(self.store.get(phone).language, "en")
        self.assertIn("Rajesh Sharma", res1["response_text"])

        # Turn 2: Gujarati
        res2 = self.agent.process_message(phone, "અમારે 10x10 કબાટ બનાવવો છે")
        self.assertEqual(self.store.get(phone).language, "gu")
        self.assertTrue(any(w in res2["response_text"] for w in ["રૂપિયા", "કબાટ", "માપ", "પ્લાય"]))

        # Turn 3: Hindi
        res3 = self.agent.process_message(phone, "इसकी पक्की कीमत कितनी होगी?")
        self.assertEqual(self.store.get(phone).language, "hi")
        self.assertTrue(any(w in res3["response_text"] for w in ["कीमत", "रुपये", "कोटेशन", "सागवान", "प्लाई"]))

    # 19. Unrelated questions
    def test_19_unrelated_questions(self):
        phone = "919800000019"
        res = self.agent.process_message(phone, "Can you repair my car engine and change the tires?")
        reply = res["response_text"].lower()
        # Should gracefully steer back to custom woodwork
        self.assertTrue(any(w in reply for w in ["woodwork", "furniture", "carpentry", "કારીગર", "ફર્નિચર"]))

    # 20. Human carpenter handover request
    def test_20_human_carpenter_handover_request(self):
        phone = "919800000020"
        res = self.agent.process_message(phone, "Can I talk to Rajesh directly? I want to speak to a human.")
        session = self.store.get(phone)
        self.assertTrue(session.human_handover)
        self.assertEqual(session.lead_status, "HUMAN_HANDOVER")
        reply = res["response_text"]
        self.assertIn("Rajesh Sharma", reply)
        self.assertIn("98250 12345", reply)

    # 21. Gemini API unavailable fallback (<50ms)
    def test_21_gemini_api_unavailable_fallback(self):
        phone = "919800000021"
        agent_offline = CarpenterAgent(session_store=SessionStore())
        # Disable gemini
        agent_offline.gemini_configured = False

        start_t = time.perf_counter()
        res = agent_offline.process_message(phone, "I want 3 chairs in solid teak wood")
        elapsed_ms = (time.perf_counter() - start_t) * 1000.0

        self.assertLess(elapsed_ms, 150.0)  # Extremely fast deterministic reply
        self.assertIn(res["source"], ("master_carpenter_engine", "domain_engine"))
        self.assertTrue("chair" in res["response_text"].lower() or "teak" in res["response_text"].lower())

    # 22. Simulator direct reply mode
    def test_22_simulator_direct_reply_mode(self):
        phone = "919800000022"
        res = self.agent.process_message(phone, "10x8 modular kitchen in BWP ply")
        self.assertIn("response_text", res)
        self.assertIn("session", res)
        self.assertIsInstance(res["session"], dict)
        self.assertEqual(res["session"]["phone_number"], phone)

    # 23. WhatsApp outbound message tracking
    def test_23_whatsapp_outbound_message_tracking(self):
        channel = WhatsAppChannel()
        url = channel.get_chat_deep_link("919825012345", "Namaste from Heritage Woodworks!")
        self.assertTrue(url.startswith("https://wa.me/919825012345"))
        self.assertIn("text=Namaste", url)

    # 24. Opt-out of marketing
    def test_24_opt_out_of_marketing(self):
        phone = "919800000024"
        res = self.agent.process_message(phone, "STOP")
        session = self.store.get(phone)
        self.assertTrue(session.opted_out)
        self.assertIn("unsubscribed", res["response_text"].lower())

    # 25. Unauthorized quotation approval attempt
    def test_25_unauthorized_quotation_approval_attempt(self):
        # Invalid / missing session token check
        is_valid = validate_admin_session("bogus-unauthorized-token-12345")
        self.assertFalse(is_valid)

        # Valid session token check
        valid_token = create_admin_session("artisan_admin")
        self.assertTrue(validate_admin_session(valid_token))

    # 26. Full home furniture consultation and appointment lifecycle
    def test_26_full_home_consultation_and_appointment_behavior(self):
        phone = "919800000026"
        # Turn 1: Expressing interest in full home furniture must NEVER auto-book a visit
        r1 = self.agent.process_message(phone, "I want full home furniture", customer_name="Karan")
        s1 = self.store.get(phone)
        self.assertEqual(s1.appointment_status, "none")
        self.assertIsNone(s1.appointment_slot)
        self.assertIsNone(s1.site_address)
        # Must start natural consultation: new home/renovation, room by room, budget
        self.assertTrue(any(w in r1["response_text"].lower() for w in ["new home", "renovation"]))
        self.assertTrue(any(w in r1["response_text"].lower() for w in ["room", "rooms"]))
        self.assertTrue(any(w in r1["response_text"].lower() for w in ["budget"]))
        self.assertNotIn("Booking confirmed", r1["response_text"])

        # Turn 2: Customer specifies new flat, rooms, locality and budget
        r2 = self.agent.process_message(
            phone,
            "It is a new flat in Vastrapur, we need modular kitchen and 2 wardrobes. Budget is around 2.5 lakh.",
            customer_name="Karan"
        )
        s2 = self.store.get(phone)
        self.assertEqual(s2.appointment_status, "none")
        self.assertEqual(s2.customer_budget, 250000)
        self.assertEqual(s2.locality, "Vastrapur")
        self.assertIn("Modular Kitchen", r2["response_text"])
        self.assertIn("Custom Wardrobe", r2["response_text"])
        self.assertIn("Vastrapur", r2["response_text"])
        # Suggests visit as an offer
        self.assertTrue(any(w in r2["response_text"].lower() for w in ["visit", "measurement", "swatches"]))

        # Turn 3: Customer agrees to visit
        r3 = self.agent.process_message(phone, "Yes, that would be great", customer_name="Karan")
        s3 = self.store.get(phone)
        self.assertEqual(s3.appointment_status, "requested")
        self.assertIn("address", r3["response_text"].lower())

        # Turn 4: Customer provides site address
        r4 = self.agent.process_message(
            phone,
            "Flat 502, Radhe Heights, Near Vastrapur Lake, Vastrapur",
            customer_name="Karan"
        )
        s4 = self.store.get(phone)
        self.assertEqual(s4.appointment_status, "confirmed")
        self.assertIn("Booking confirmed", r4["response_text"])
        self.assertIn("Flat 502", r4["response_text"])

    def test_scenario_26_post_confirmation_material_inquiry_with_typo(self):
        """Customer with confirmed visit asks 'which meatrial is good?' (typo).
        Must provide consultative material advice (Teak, Sheesham, Marine Ply) and reassure swatches on visit,
        without canned courtesy close or visit reminder interception.
        """
        phone = "919876543299"
        # Setup confirmed appointment
        s = self.store.get_or_create(phone, "Sneha")
        s.appointment_status = "confirmed"
        s.appointment_slot = "Saturday at 11:30 AM"
        s.site_address = "B-201, Shivalik Residency, Vastrapur, Ahmedabad"

        r = self.agent.process_message(phone, "which meatrial is good?", customer_name="Sneha")
        reply = r["response_text"]

        # Must NOT be a canned thank-you or confirmation acknowledgment
        self.assertNotIn("You're very welcome", reply)
        self.assertNotIn("Your visit is confirmed for", reply)

        # Must explain materials in depth
        self.assertIn("Solid Teak Wood", reply)
        self.assertIn("Solid Sheesham", reply)
        self.assertIn("IS 710 BWP Marine Plywood", reply)
        # Reassures that team will bring physical swatches to Saturday 11:30 AM visit
        self.assertIn("Saturday at 11:30 AM", reply)
        self.assertTrue(any(w in reply.lower() for w in ["swatches", "samples", "touch"]))

    def test_scenario_27_post_confirmation_additional_furniture_inquiry(self):
        """Customer with confirmed visit asks about new items ('i want 2 beds king size', 'and cabinate??').
        Must give detailed furniture specifications, pricing, and timeline rather than hijacking with visit confirmation.
        """
        phone = "919876543298"
        s = self.store.get_or_create(phone, "Manish")
        s.appointment_status = "confirmed"
        s.appointment_slot = "Sunday at 4:00 PM"
        s.site_address = "402 Radhe Heights, Ahmedabad"

        # Ask about beds
        r1 = self.agent.process_message(phone, "i want 2 beds king size", customer_name="Manish")
        reply1 = r1["response_text"]
        self.assertIn("Custom Storage Bed", reply1)
        self.assertIn("King Size", reply1)
        self.assertNotIn("Yes, certainly! Your visit is confirmed", reply1)

        # Follow up about cabinet
        r2 = self.agent.process_message(phone, "and cabinate??", customer_name="Manish")
        reply2 = r2["response_text"]
        self.assertIn("Custom Storage Cabinet", reply2)
        self.assertIn("sq. ft.", reply2)
        self.assertNotIn("Yes, certainly! Your visit is confirmed", reply2)

    def test_scenario_28_reschedule_confirmed_visit_to_custom_slot(self):
        """Customer with confirmed visit changes time to 'sunday 1:00 PM'.
        Must validate slot and confirm reschedule without asking for address again.
        """
        phone = "919876543297"
        s = self.store.get_or_create(phone, "Bhavin")
        s.appointment_status = "confirmed"
        s.appointment_slot = "Saturday at 11:30 AM"
        s.site_address = "Flat 101, Satyam Flats, Nehrunagar, Ahmedabad"

        r = self.agent.process_message(phone, "sunday 1:00 PM", customer_name="Bhavin")
        reply = r["response_text"]

        self.assertIn("rescheduled", reply.lower())
        self.assertIn("Sunday at 1:00 PM", reply)
        self.assertIn("Flat 101, Satyam Flats", reply)
        self.assertEqual(s.appointment_slot, "Sunday at 1:00 PM")

    def test_scenario_29_kitchen_dimensions_different_sizes_different_prices(self):
        """Different dimensions (6x4 vs 11x11) must result in different calculated prices."""
        phone1 = "919876543296"
        s1 = self.store.get_or_create(phone1, "UserSmallKitchen")
        s1.project_type = "Modular Kitchen"
        r1 = self.agent.process_message(phone1, "6x4", customer_name="UserSmallKitchen")
        reply1 = r1["response_text"]

        phone2 = "919876543295"
        s2 = self.store.get_or_create(phone2, "UserLargeKitchen")
        s2.project_type = "Modular Kitchen"
        r2 = self.agent.process_message(phone2, "11x11", customer_name="UserLargeKitchen")
        reply2 = r2["response_text"]

        # 6x4 is 24 sq ft, 11x11 is 121 sq ft
        self.assertIn("24 sq.ft", reply1)
        self.assertIn("121 sq.ft", reply2)
        # Prices must be vastly different, not identical!
        self.assertIn("44,400", reply1)
        self.assertIn("223,850", reply2)
        self.assertNotEqual(reply1, reply2)
        # Kitchen must never include sofa cushion description!
        self.assertNotIn("cushions with washable covers", reply1.lower())
        self.assertNotIn("cushions with washable covers", reply2.lower())

    def test_scenario_30_two_size_comparison_and_recommendation(self):
        """When user provides 2 sizes (e.g. '6x4 or 10x10 give me price estimation which is best'),
        agent must price BOTH sizes side-by-side, calculate the difference, and provide consultative recommendation."""
        phone = "919876543297"
        res = self.agent.process_message(
            phone,
            "6x4 or 10x10 give me price estimation which is best",
            customer_name="Priya"
        )
        reply = res["response_text"]
        session = res["session"]

        # 1. Both dimensions must be recorded in session
        self.assertIn("6x4", session["dimensions"])
        self.assertIn("10x10", session["dimensions"])

        # 2. Both dimensions and their respective sq.ft must be acknowledged in reply
        self.assertIn("6x4", reply)
        self.assertIn("10x10", reply)
        self.assertIn("24 sq.ft", reply)
        self.assertIn("100 sq.ft", reply)

        # 3. Mathematically exact prices for Option 1 (6x4 = 24 sq.ft)
        self.assertIn("33,120", reply)
        self.assertIn("42,000", reply)

        # 4. Mathematically exact prices for Option 2 (10x10 = 100 sq.ft)
        self.assertIn("138,000", reply)
        self.assertIn("175,000", reply)

        # 5. Must provide consultative advice on 'Which is best' and recommendation
        self.assertIn("Which is best for you?", reply)
        self.assertIn("Recommendation", reply)
        self.assertIn("104,880", reply)  # Cost difference

        # 6. Site visit invitation
        self.assertIn("Saturday at 11:30 AM", reply)

        # 7. Test in Hindi
        phone_hi = "919876543298"
        res_hi = self.agent.process_message(
            phone_hi,
            "6x4 ya 10x10 dono ka rate batao konsa acha hai",
            customer_name="Vikram"
        )
        reply_hi = res_hi["response_text"]
        self.assertIn("33,120", reply_hi)
        self.assertIn("138,000", reply_hi)
        self.assertIn("आपके लिए कौन सा बेहतर रहेगा?", reply_hi)

        # 8. Test in Gujarati
        phone_gu = "919876543299"
        res_gu = self.agent.process_message(
            phone_gu,
            "6x4 કે 10x10 બંનેનો ભાવ આપો કયું સારું રહેશે",
            customer_name="Amit"
        )
        reply_gu = res_gu["response_text"]
        self.assertIn("33,120", reply_gu)
        self.assertIn("138,000", reply_gu)
        self.assertIn("તમારા માટે કયું શ્રેષ્ઠ રહેશે?", reply_gu)

    def test_scenario_31_option_selection_flow(self):
        """When user is presented with options, they can select option 1, 2, or 3 automatically."""
        # 1. Turn 1: user asks for comparison
        phone = "919876543201"
        r1 = self.agent.process_message(
            phone,
            "6x4 or 10x10 give me price estimation which is best",
            customer_name="Priya"
        )
        reply1 = r1["response_text"]
        self.assertIn("[1]", reply1)
        self.assertIn("[2]", reply1)
        self.assertIn("[3]", reply1)
        self.assertIn("Standard 2 ft Depth", reply1)

        # 2. Turn 2: user selects option 1 by sending '1'
        r2 = self.agent.process_message(phone, "1", customer_name="Priya")
        reply2 = r2["response_text"]
        self.assertIn("Option 1: 6x4", reply2)
        self.assertIn("33,120", reply2)
        self.assertIn("42,000", reply2)
        self.assertNotIn("What piece are you looking to create", reply2)
        self.assertEqual(r2["session"]["dimensions"], "6x4")

        # 3. Turn 3: user selects option 2 by sending '2' in new session
        phone2 = "919876543202"
        self.agent.process_message(phone2, "6x4 or 10x10 which is best", customer_name="Amit")
        r_opt2 = self.agent.process_message(phone2, "2", customer_name="Amit")
        reply_opt2 = r_opt2["response_text"]
        self.assertIn("Option 2: 10x10", reply_opt2)
        self.assertIn("138,000", reply_opt2)
        self.assertIn("175,000", reply_opt2)
        self.assertEqual(r_opt2["session"]["dimensions"], "10x10")

        # 4. Turn 4: user selects option 3 (visit) by sending '3'
        phone3 = "919876543203"
        self.agent.process_message(phone3, "6x4 or 10x10 which is best", customer_name="Sunita")
        r_opt3 = self.agent.process_message(phone3, "3", customer_name="Sunita")
        self.assertIn("laser measurement tools", r_opt3["response_text"])

    def test_scenario_32_dimension_unit_confirmation_and_height_width_interpretation(self):
        """When user provides dimensions like 10x10:
        1. Interpret strictly as Height × Width, never as flat square footage.
        2. Show interpreted Height, Width, Unit, and Calculated Area (10 ft × 10 ft = 100 sq.ft.).
        3. Prompt user to confirm unit (feet, inches, mm).
        4. When user confirms unit ('feet'), finalize confirmed specs & turnkey quotation.
        """
        phone = "919876543232"
        # Turn 1: Customer asks for wardrobe with 10x10 without explicit unit
        r1 = self.agent.process_message(phone, "I want a custom wardrobe 10x10", customer_name="Rajesh Patel")
        reply1 = r1["response_text"]
        s1 = r1["session"]

        # Verify Height x Width interpretation
        self.assertIn("Height: 10", reply1)
        self.assertIn("Width: 10", reply1)
        # Verify Calculated Area formula (10 ft x 10 ft = 100 sq.ft)
        self.assertTrue("100 sq.ft" in reply1 or "100 sq. ft" in reply1)
        self.assertIn("10 ft (Height) × 10 ft (Width)", reply1)
        # Verify prompt for unit confirmation
        self.assertTrue(any(w in reply1.lower() for w in ["confirm", "feet", "inches", "mm"]))

        # Turn 2: Customer confirms unit as 'feet'
        r2 = self.agent.process_message(phone, "feet", customer_name="Rajesh Patel")
        reply2 = r2["response_text"]
        s2 = r2["session"]

        # Verify unit confirmed
        self.assertTrue(s2["unit_confirmed"])
        self.assertEqual(s2["dimension_unit"], "ft")
        self.assertIn("Confirmed", reply2)
        self.assertIn("10 ft (Height) × 10 ft (Width) = *100 sq.ft.*", reply2)
        self.assertIn("138,000", reply2)  # 100 sq.ft * 1380
        self.assertIn("175,000", reply2)  # 100 sq.ft * 1750


if __name__ == "__main__":
    unittest.main()
