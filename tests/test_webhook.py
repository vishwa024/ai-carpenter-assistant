"""Comprehensive unit and integration tests for AI Carpenter Assistant.

Tests:
1. Message Deduplication (preventing double-replies)
2. Carpenter AI Agent Brain (Persona, Multi-turn context, Scope extraction)
3. Outbound WhatsApp Web bridge (wa.me deep links)
"""
import hashlib
import hmac
import json
import unittest

from app.agent import CarpenterAgent, SessionStore
from app.config import Config
from app.web import Deduplicator, verify_hmac_signature
from app.whatsapp import WhatsAppChannel


class TestDeduplication(unittest.TestCase):
    """Test thread-safe message deduplication logic."""

    def test_deduplicator_prevents_duplicate_processing(self):
        dedup = Deduplicator(ttl_seconds=60.0)
        msg_id = "wamid.HBgL123456789"

        # First delivery: should not be marked as duplicate
        self.assertFalse(dedup.is_duplicate(msg_id))

        # Immediate second delivery (Meta webhook retry): should be flagged as duplicate
        self.assertTrue(dedup.is_duplicate(msg_id))

        # Different message ID: should not be duplicate
        self.assertFalse(dedup.is_duplicate("wamid.HBgL987654321"))


class TestCarpenterAgent(unittest.TestCase):
    """Test Master Carpenter AI Persona, metadata extraction, and multi-turn context."""

    def setUp(self):
        from app.database import db
        conn = db.get_connection()
        conn.execute("DELETE FROM appointments")
        conn.commit()
        self.store = SessionStore()
        self.agent = CarpenterAgent(session_store=self.store)

    def test_first_turn_greeting_and_options(self):
        res = self.agent.process_message(
            sender_phone="9876543210",
            message_text="Hello, I am interested in custom furniture.",
            customer_name="Priya Sharma",
        )
        self.assertEqual(res["recipient_id"], "9876543210")
        reply = res["response_text"]
        self.assertIn("Rajesh Sharma", reply)
        self.assertIn("Heritage Woodworks", reply)
        # Verify WhatsApp mobile formatting (e.g. bold asterisks and emojis)
        self.assertIn("*", reply)

    def test_modular_kitchen_extraction_and_dimensions(self):
        self.agent.process_message(
            sender_phone="9876543210",
            message_text="We need an L-shaped modular kitchen around 10x8 ft in BWP marine ply with acrylic shutters.",
            customer_name="Priya Sharma",
        )
        session = self.store.get("9876543210")
        self.assertIsNotNone(session)
        self.assertEqual(session.project_type, "Modular Kitchen")
        self.assertIn("10x8", session.dimensions.lower())
        self.assertIn("IS 710 Marine Plywood (BWP)", session.preferred_materials)
        self.assertIn("High-Gloss Acrylic Finish", session.preferred_materials)

    def test_teak_dining_table_extraction(self):
        self.agent.process_message(
            sender_phone="9811122233",
            message_text="Looking for an 8-seater solid Teak wood dining table with PU polish.",
            customer_name="Vikram",
        )
        session = self.store.get("9811122233")
        self.assertIsNotNone(session)
        self.assertEqual(session.project_type, "Solid Wood Dining Table")
        self.assertIn("First-Grade Teak (Sagwan)", session.preferred_materials)
        self.assertIn("Polyurethane (PU) Polish", session.preferred_materials)

    def test_measurement_appointment_booking(self):
        res = self.agent.process_message(
            sender_phone="9811122233",
            message_text="Can you visit our apartment this Saturday morning for laser measurements?",
            customer_name="Vikram",
        )
        session = self.store.get("9811122233")
        self.assertEqual(session.appointment_status, "confirmed")
        self.assertIn("Saturday", session.appointment_slot)
        # Master carpenter reply should mention booking
        self.assertTrue(any(w in res["response_text"].lower() for w in ["booking", "confirmed", "visit"]))

    def test_yes_after_scheduling_offer(self):
        """Test that saying 'yes' after the agent suggests a measurement visit schedules slots without asking for dimensions again."""
        phone = "9822233344"
        # 1. Customer provides kitchen dimensions
        res1 = self.agent.process_message(
            sender_phone=phone,
            message_text="We need an L-shaped modular kitchen around 10x8 ft in BWP marine ply.",
        )
        self.assertIn("Budget Guide", res1["response_text"])
        self.assertIn("Timeline", res1["response_text"])
        self.assertIn("15-minute measurement visit", res1["response_text"])

        # 2. Customer simply says "yes" to schedule
        res2 = self.agent.process_message(
            sender_phone=phone,
            message_text="yes",
        )
        session = self.store.get(phone)
        # Verify it DOES NOT ask for dimensions again
        self.assertNotIn("What are the rough wall or room dimensions", res2["response_text"])
        self.assertIn("Saturday at 11:30 AM", res2["response_text"])
        self.assertIn("Sunday at 4:00 PM", res2["response_text"])

        # 3. Customer picks Saturday slot
        res3 = self.agent.process_message(
            sender_phone=phone,
            message_text="Saturday at 11:30 AM, Flat 402 Green Glen",
        )
        self.assertIn("Booking confirmed", res3["response_text"])

        # 4. Customer says "ok thank you" -> Must NOT re-ask for booking slots!
        res4 = self.agent.process_message(
            sender_phone=phone,
            message_text="ok thank you",
        )
        self.assertNotIn("Which slot suits you best", res4["response_text"])
        self.assertNotIn("We currently have slots open", res4["response_text"])
        self.assertIn("welcome", res4["response_text"].lower())

    def test_sechudel_meeting_typo(self):
        """Test that typing 'sechudel meeting' requests visit without asking for dimensions in loop."""
        phone = "9833344455"
        res = self.agent.process_message(
            sender_phone=phone,
            message_text="sechudel meeting",
        )
        self.assertNotIn("What are the rough wall or room dimensions", res["response_text"])
        self.assertIn("Saturday", res["response_text"])

    def test_bargaining_low_budget_bed(self):
        """Test master carpenter negotiation when customer budget is too low (e.g. 15,000 for bed)."""
        phone = "9877788899"
        # 1. Customer asks for bed
        self.agent.process_message(phone, "We need a custom storage bed with hydraulic lift.")
        
        # 2. Customer provides low budget
        res2 = self.agent.process_message(phone, "my budget is 15000 Rs.")
        session = self.store.get(phone)
        self.assertEqual(session.customer_budget, 15000)
        reply = res2["response_text"]
        # Must acknowledge budget respectfully
        self.assertIn("15,000", reply)
        # Must offer value-engineering compromise (Platform/Drawer bed at 22,000 - 25,000)
        self.assertTrue("22,000" in reply or "25,000" in reply)
        # Must NOT just repeat the King Hydraulic price as a dimension
        self.assertNotIn("Got your specifications for Custom Storage Bed (your specified scale)", reply)

    def test_bargaining_discount_request(self):
        """Test courtesy discount offer when customer asks for discount."""
        phone = "9877788898"
        self.agent.process_message(phone, "Looking for a modular kitchen.")
        res = self.agent.process_message(phone, "Can you give some discount or best price?")
        self.assertTrue(any(w in res["response_text"].lower() for w in ["discount", "5%", "8%", "harness", "courtesy"]))


class TestWhatsAppChannel(unittest.TestCase):
    """Test outbound WhatsApp Web bridge and wa.me deep links."""

    def setUp(self):
        from app.database import db
        conn = db.get_connection()
        conn.execute("DELETE FROM appointments")
        conn.commit()

    def test_web_url(self):
        channel = WhatsAppChannel()
        self.assertEqual(channel.get_web_url(), "https://web.whatsapp.com")

    def test_chat_deep_link(self):
        channel = WhatsAppChannel()
        self.assertEqual(channel.get_chat_deep_link("9876543210"), "https://wa.me/9876543210")
        self.assertEqual(channel.get_chat_deep_link("+91 98765 43210"), "https://wa.me/919876543210")
        self.assertEqual(channel.get_chat_deep_link("919876543210"), "https://wa.me/919876543210")

    def test_chat_deep_link_with_prefill_text(self):
        """Deep link must URL-encode the pre-filled message text."""
        channel = WhatsAppChannel()
        link = channel.get_chat_deep_link("919876543210", prefill_text="Namaste! Your table is ready.")
        self.assertTrue(link.startswith("https://wa.me/919876543210?text="))
        # Encoded text must not contain raw spaces or '!'
        self.assertNotIn(" ", link)
        self.assertIn("Namaste%21%20Your%20table%20is%20ready.", link)
        # Round-trip the query string back to the original message
        import urllib.parse

        parsed = urllib.parse.urlparse(link)
        self.assertEqual(
            urllib.parse.parse_qs(parsed.query)["text"][0],
            "Namaste! Your table is ready.",
        )

    def test_simulation_dispatch(self):
        channel = WhatsAppChannel()
        res = channel.send_message("9876543210", "Namaste! Your appointment is confirmed.")
        self.assertEqual(res["status"], "whatsapp_web")
        self.assertIn("deep_link", res)
        self.assertEqual(res["deep_link"], "https://wa.me/9876543210")
        self.assertEqual(len(channel.outbound_history), 1)
        record = channel.outbound_history[0]
        self.assertEqual(record["recipient_id"], "9876543210")
        self.assertIn("appointment is confirmed", record["message_text"])
        self.assertEqual(record["channel"], "whatsapp_web")

    def test_gujarati_inquiry_and_reply(self):
        """Test Gujarati language inquiry produces authentic Gujarati response."""
        agent = CarpenterAgent(SessionStore())
        phone = "919876500001"
        res = agent.process_message(
            sender_phone=phone,
            message_text="મને ૬ સીટર ડાઇનિંગ ટેબલ બનાવવું છે, સાગવાન લાકડામાં શું ભાવ થશે?",
        )
        # Should detect Gujarati and reply in Gujarati
        self.assertEqual(res["session"]["language"], "gu")
        self.assertIn("બજેટ", res["response_text"])
        self.assertIn("₹38,000", res["response_text"])
        self.assertIn("શનિવારે", res["response_text"])

    def test_hindi_sofa_inquiry_and_reply(self):
        """Test Hindi / Hinglish sofa inquiry produces authentic Hindi response."""
        agent = CarpenterAgent(SessionStore())
        phone = "919876500002"
        res = agent.process_message(
            sender_phone=phone,
            message_text="मुझे ३ सीटर सोफा बनवाना है, क्या खर्चा आएगा?",
        )
        self.assertEqual(res["session"]["language"], "hi")
        self.assertIn("बजट", res["response_text"])
        self.assertIn("₹22,000", res["response_text"])
        self.assertIn("शनिवार", res["response_text"])

    def test_no_time_chat_confirmation_english(self):
        """Test customer who has no time for in-person visit gets chat confirmation photo request."""
        agent = CarpenterAgent(SessionStore())
        phone = "919876500003"
        # 1. State project
        agent.process_message(phone, "We need a fitted wardrobe for master bedroom.")
        # 2. Customer says they don't have time to visit
        res = agent.process_message(phone, "I don't have time for a visit this weekend, can we confirm in chat?")
        self.assertIn("No problem at all", res["response_text"])
        self.assertIn("Room / Wall Photos", res["response_text"])
        self.assertIn("Approximate Measurements", res["response_text"])
        self.assertIn("Design Reference", res["response_text"])

    def test_no_time_chat_confirmation_gujarati(self):
        """Test Gujarati customer who is busy gets Gujarati chat confirmation photo request."""
        agent = CarpenterAgent(SessionStore())
        phone = "919876500004"
        agent.process_message(phone, "કબાટ બનાવવો છે")
        res = agent.process_message(phone, "રૂબરૂ મળવાનો સમય નથી, ચેટમાં કહો")
        self.assertEqual(res["session"]["language"], "gu")
        self.assertIn("ચિંતા કરશો નહીં", res["response_text"])
        self.assertIn("દીવાલના ફોટા", res["response_text"])
        self.assertIn("અંદાજિત માપ", res["response_text"])

    def test_customer_shared_photos_acknowledgment(self):
        """Test customer sharing photos gets craftsman photo review acknowledgment."""
        agent = CarpenterAgent(SessionStore())
        phone = "919876500005"
        res = agent.process_message(phone, "I have sent the photos of my bedroom wall and Pinterest design.")
        self.assertIn("sharing the photos", res["response_text"].lower())
        self.assertIn("itemized quotation", res["response_text"].lower())

    def test_window_khidkhi_extraction(self):
        """Test window inquiry 'muje 2 khidkhi banani hai' recognizes 2 windows and asks for dimensions & mesh."""
        agent = CarpenterAgent(SessionStore())
        phone = "919876500006"
        res = agent.process_message(phone, "muje 2 khidkhi banani hai", customer_name="Rahul")
        self.assertEqual(res["session"]["project_type"], "Custom Wooden Windows")
        self.assertIn("खिड़की", res["response_text"])
        self.assertIn("सागवान", res["response_text"])
        self.assertIn("4x4", res["response_text"])

    def test_human_conversation_flow_no_repeating_templates(self):
        """Test Parag Patel live conversation simulation: multi-turn distinct human replies with exact math."""
        agent = CarpenterAgent(SessionStore())
        phone = "8589951393939"
        name = "Parag Patel"

        # Turn 1: Cabinet inquiry
        r1 = agent.process_message(phone, "Cabinet", customer_name=name)
        self.assertIn("Parag", r1["response_text"])
        self.assertIn("Custom Storage Cabinet", r1["response_text"])

        # Turn 2: Exact dimensions 10*20feet cabinet
        r2 = agent.process_message(phone, "10*20feet cabinet", customer_name=name)
        self.assertIn("200 sq.ft", r2["response_text"])
        self.assertIn("276,000", r2["response_text"])
        self.assertIn("350,000", r2["response_text"])
        self.assertNotEqual(r1["response_text"], r2["response_text"])

        # Turn 3: Labour & transport inquiry - MUST NOT repeat previous message!
        r3 = agent.process_message(phone, "What would be the total cost including labour and transport", customer_name=name)
        self.assertIn("Labour", r3["response_text"])
        self.assertIn("Transport", r3["response_text"])
        self.assertIn("276,000", r3["response_text"])
        self.assertNotEqual(r2["response_text"], r3["response_text"])

        # Turn 4: Exact quote request
        r4 = agent.process_message(phone, "Share me the exact quote", customer_name=name)
        self.assertIn("official workshop quotation", r4["response_text"].lower())
        self.assertIn("Option A", r4["response_text"])
        self.assertIn("Option B", r4["response_text"])
        self.assertNotEqual(r3["response_text"], r4["response_text"])

        # Turn 5: Material selection - Laminate
        r5 = agent.process_message(phone, "Laminate", customer_name=name)
        self.assertIn("Laminate", r5["response_text"])
        self.assertIn("276,000", r5["response_text"])
        self.assertNotEqual(r4["response_text"], r5["response_text"])

        # Turn 6: Material selection - PU
        r6 = agent.process_message(phone, "PU", customer_name=name)
        self.assertIn("PU", r6["response_text"])
        self.assertIn("350,000", r6["response_text"])
        self.assertNotEqual(r5["response_text"], r6["response_text"])

        # Turn 7: Booking site visit
        r7 = agent.process_message(phone, "Come for visit", customer_name=name)
        self.assertIn("Saturday at 11:30 AM", r7["response_text"])
        self.assertIn("Sunday at 4:00 PM", r7["response_text"])

        # Turn 8: Confirmation with landmark
        r8 = agent.process_message(phone, "Saturday is ok and landmark is sosyo Circle", customer_name=name)
        self.assertIn("Booking confirmed", r8["response_text"])
        self.assertIn("Saturday", r8["response_text"])

    def test_cabinate_typo_in_extended_chat(self):
        """Verify that 'cabinate' typo is recognized in ongoing multi-turn conversations."""
        agent = CarpenterAgent(SessionStore())
        phone = "919876500007"
        agent.process_message(phone, "Hello Rajesh ji", customer_name="Priya")
        agent.process_message(phone, "How are you?", customer_name="Priya")
        agent.process_message(phone, "Good to connect", customer_name="Priya")
        res = agent.process_message(phone, "i want to make cabinate", customer_name="Priya")

        # Must recognize Custom Storage Cabinet and NOT fall back to generic question
        self.assertEqual(res["session"]["project_type"], "Custom Storage Cabinet")
        self.assertIn("Custom Storage Cabinet", res["response_text"])
        self.assertIn("1,200", res["response_text"])
        self.assertNotIn("What piece are you looking to create", res["response_text"])

    def test_multi_item_inquiry_single_message(self):
        """Verify that asking for multiple furniture items generates distinct itemized quotes."""
        agent = CarpenterAgent(SessionStore())
        phone = "919876500008"
        res = agent.process_message(phone, "i want wardrobe and dining table", customer_name="Priya")

        self.assertIn("Custom Wardrobe", res["response_text"])
        self.assertIn("Solid Wood Dining Table", res["response_text"])
        self.assertIn("95,000", res["response_text"])
        self.assertIn("38,000", res["response_text"])

    def test_visit_acceptance_haa_aa_jaiye_and_no_others_ji(self):
        """Verify that 'Haa aa jaiye' accepts site visit offer, locks Saturday slot, asks for address,
        and never addresses the user as 'others ji' or sends generic sofa quote template."""
        agent = CarpenterAgent(SessionStore())
        phone = "919876500099"

        # Turn 1: Customer asks about sofa, with WhatsApp pushName set to 'others'
        r1 = agent.process_message(phone, "sofa banana hai", customer_name="others")
        self.assertNotIn("others ji", r1["response_text"].lower())
        self.assertNotIn("others", r1["response_text"].lower())
        self.assertIn("Custom Wooden Sofa", r1["response_text"])

        # Turn 2: Customer selects PU finish
        r2 = agent.process_message(phone, "PU finish", customer_name="others")
        self.assertNotIn("others ji", r2["response_text"].lower())
        self.assertIn("शनिवार सुबह 11:30 बजे", r2["response_text"])
        self.assertIn("रविवार शाम 4:00 बजे", r2["response_text"])

        # Turn 3: Customer agrees to visit: "Haa aa jaiye"
        r3 = agent.process_message(phone, "Haa aa jaiye", customer_name="others")
        self.assertNotIn("others ji", r3["response_text"].lower())
        self.assertNotIn("others", r3["response_text"].lower())
        # Must confirm Saturday 11:30 AM and ask for complete address & landmark
        self.assertIn("शनिवार सुबह 11:30 बजे", r3["response_text"])
        self.assertIn("पता", r3["response_text"])
        self.assertIn("लैंडमार्क", r3["response_text"])
        # Must NOT repeat the generic budget template or ask for room dimensions again
        self.assertNotIn("अनुमानित बजट गाइड", r3["response_text"])
        self.assertNotIn("कमरे या दीवार का अंदाज़न साइज़ क्या है", r3["response_text"])

        # Turn 4: Customer shares address: "Flat 402, Sosyo Circle"
        r4 = agent.process_message(phone, "Flat 402, Sosyo Circle", customer_name="others")
        self.assertIn("बुकिंग पक्की हो गई", r4["response_text"])
        self.assertIn("Flat 402, Sosyo Circle", r4["response_text"])
        self.assertIn("30 मिनट", r4["response_text"])

        # Turn 5: Customer courtesy close: "Theek hai"
        r5 = agent.process_message(phone, "Theek hai", customer_name="others")
        self.assertIn("धन्यवाद", r5["response_text"])
        self.assertNotIn("अनुमानित बजट गाइड", r5["response_text"])

    def test_sequential_sofa_flow_and_no_duplicate_questions(self):
        """Verify sequential conversational flow: 'I want to make 3 sofa' produces exact 3-seater quote,
        never asks 'What piece are you looking to create', and smoothly books appointment."""
        agent = CarpenterAgent(SessionStore())
        phone = "919876500111"

        # Turn 1: Customer states piece and size in English
        r1 = agent.process_message(phone, "I want to make 3 sofa", customer_name="hittu Clg")
        self.assertEqual(r1["session"]["project_type"], "Custom Wooden Sofa")
        self.assertEqual(r1["session"]["dimensions"], "3-Seater")
        self.assertEqual(r1["session"]["language"], "en")
        self.assertIn("Custom Wooden Sofa", r1["response_text"])
        self.assertIn("3-Seater", r1["response_text"])
        self.assertIn("22,000", r1["response_text"])
        self.assertIn("Saturday at 11:30 AM", r1["response_text"])
        self.assertNotIn("What piece are you looking to create", r1["response_text"])
        self.assertNotIn("What piece are you planning to make", r1["response_text"])

        # Turn 2: Customer agrees to visit
        r2 = agent.process_message(phone, "Sure, Saturday 11:30 is good", customer_name="hittu Clg")
        self.assertEqual(r2["session"]["appointment_status"], "requested")
        self.assertIn("Saturday at 11:30 AM", r2["response_text"])
        self.assertIn("address", r2["response_text"].lower())
        self.assertNotIn("What piece are you looking to create", r2["response_text"])

        # Turn 3: Customer provides address
        r3 = agent.process_message(phone, "Flat 402, Royal Residency, Pal Road", customer_name="hittu Clg")
        self.assertEqual(r3["session"]["appointment_status"], "confirmed")
        self.assertIn("Booking confirmed", r3["response_text"])
        self.assertIn("Flat 402", r3["response_text"])
        self.assertIn("30 minutes", r3["response_text"])

    def test_10x10_cabinet_dimension_no_re_ask(self):
        """Verify '10×10' with multiplication symbol calculates 100 sq.ft turnkey quote and never asks for size again."""
        agent = CarpenterAgent(SessionStore())
        phone = "919876500222"

        # Turn 1: Customer asks for Custom Storage Cabinet in Gujarati
        r1 = agent.process_message(phone, "સ્ટોરેજ કેબિનેટ બનાવવી છે")
        self.assertEqual(r1["session"]["project_type"], "Custom Storage Cabinet")
        self.assertIn("Custom Storage Cabinet", r1["response_text"])

        # Turn 2: Customer provides dimensions '10×10' (with Unicode multiplication \u00d7)
        r2 = agent.process_message(phone, "10×10")
        self.assertEqual(r2["session"]["dimensions"], "10x10")
        self.assertIn("100 ચોરસ ફૂટ", r2["response_text"])
        self.assertIn("138,000", r2["response_text"])
        self.assertIn("175,000", r2["response_text"])
        # Crucial check: Must NEVER ask for dimensions again!
        self.assertNotIn("તમારી અંદાજિત રૂમ/દીવાલની સાઈઝ", r2["response_text"])
        self.assertNotIn("બેઠક માપ શું છે", r2["response_text"])


    def test_final_price_only_no_timeline_no_questions_no_visiting(self):
        """Verify that when customer asks 'what your final price', the agent returns ONLY the final price
        without timeline, without asking dimensions/finish questions, and without proposing a site visit."""
        agent = CarpenterAgent(SessionStore())
        phone = "919876500333"

        # Turn 1: Customer asks about cabinet
        agent.process_message(phone, "Custom Storage Cabinet", customer_name="Priya")

        # Turn 2: Customer asks 'what your final price'
        r = agent.process_message(phone, "what your final price", customer_name="Priya")
        reply = r["response_text"]

        # Must contain final workshop rates
        self.assertIn("1,250", reply)
        self.assertIn("1,350", reply)
        self.assertIn("1,650", reply)
        self.assertIn("1,750", reply)

        # Must NOT contain timeline
        self.assertNotIn("Timeline", reply)
        self.assertNotIn("timeline", reply)
        self.assertNotIn("working days", reply)

        # Must NOT ask dimension or finish questions
        self.assertNotIn("What are your approximate room", reply)
        self.assertNotIn("Do you have a preferred finish", reply)
        self.assertNotIn("1.", reply)
        self.assertNotIn("2.", reply)

        # Must NOT propose site visit
        self.assertNotIn("Saturday", reply)
        self.assertNotIn("Sunday", reply)
        self.assertNotIn("measurement visit", reply)
        self.assertNotIn("visit", reply.lower())

    def test_windows_quantity_pricing_and_concise_discovery(self):
        """Verify that '3 windows' returns ballpark turnkey pricing for 3 windows."""
        agent = CarpenterAgent(SessionStore())
        phone = "919876500444"
        r = agent.process_message(phone, "3 windows", customer_name="Priya")
        reply = r["response_text"]

        self.assertIn("18,000", reply)
        self.assertIn("22,000", reply)
        self.assertIn("3 windows", reply)
        self.assertIn("approximate dimensions", reply.lower())

    def test_cabinet_discovery_concise_and_no_seating_size(self):
        """Verify that 'cabinate' gives clean discovery without asking for seating size."""
        agent = CarpenterAgent(SessionStore())
        phone = "919876500555"
        r = agent.process_message(phone, "cabinate", customer_name="Priya")
        reply = r["response_text"]

        self.assertIn("Custom Storage Cabinet", reply)
        self.assertIn("1,200", reply)
        self.assertIn("1,800", reply)
        self.assertNotIn("seating size", reply.lower())
        self.assertNotIn("seating", reply.lower())
        self.assertNotIn("1.", reply)
        self.assertNotIn("2.", reply)



    def test_address_with_plaza_wing_and_no_digits(self):
        """Verify that address with plaza, wing, and no digits confirms appointment without repeating prompt."""
        agent = CarpenterAgent(SessionStore())
        phone = "917600099774"
        r1 = agent.process_message(phone, "Schedule visit tomorrow", customer_name="Priya")
        self.assertIn("address", r1["response_text"].lower())

        r2 = agent.process_message(phone, "gneshplaza B wing, nehrunager,ahmedabad", customer_name="Priya")
        reply = r2["response_text"]
        session = agent.sessions.get(phone)

        self.assertEqual(session.appointment_status, "confirmed")
        self.assertIn("Booking confirmed", reply)
        self.assertIn("gneshplaza", reply)
        self.assertNotIn("Please share your complete address", reply)

    def test_haa_aa_jaiye_visit_affirmation_and_address(self):
        """Verify that 'Haa aa jaiye' affirms site visit and following address confirms booking."""
        agent = CarpenterAgent(SessionStore())
        phone = "917600099775"
        agent.process_message(phone, "सोफा बनवाना है")
        agent.process_message(phone, "5 seater")
        
        # Customer says Haa aa jaiye
        r3 = agent.process_message(phone, "Haa aa jaiye")
        s3 = agent.sessions.get(phone)
        self.assertEqual(s3.appointment_status, "requested")
        self.assertIn("पता", r3["response_text"])
        self.assertNotIn("अनुमानित बजट गाइड", r3["response_text"])

        # Customer sends address
        r4 = agent.process_message(phone, "gneshplaza B wing, nehrunager,ahmedabad")
        s4 = agent.sessions.get(phone)
        self.assertEqual(s4.appointment_status, "confirmed")
        self.assertIn("बुकिंग पक्की हो गई", r4["response_text"])
        self.assertIn("gneshplaza", r4["response_text"])


    def test_photo_upload_inability_handling(self):
        """Verify that customer stating inability to send/upload photos gets helpful alternative, never false quote."""
        agent = CarpenterAgent(SessionStore())
        phone = "919999900088"
        
        # Test 1: "user cannot send pic"
        r1 = agent.process_message(phone, "user cannot send pic")
        reply1 = r1["response_text"]
        self.assertNotIn("Thank you so much for sharing the photos", reply1)
        self.assertNotIn("within 2 hours", reply1)
        self.assertIn("No worries", reply1)
        self.assertIn("Approximate Dimensions", reply1)
        self.assertIn("laser measurement", reply1)

        # Test 2: Gujarati inability
        phone_gu = "919999900089"
        r2 = agent.process_message(phone_gu, "ફોટો અપલોડ નથી થતો")
        reply2 = r2["response_text"]
        self.assertNotIn("મોકલવા બદલ ખૂબ ખૂબ આભાર", reply2)
        self.assertIn("ચિંતા કરશો નહીં", reply2)
        self.assertIn("અંદાજિત માપ", reply2)

        # Test 3: Hindi inability
        phone_hi = "919999900090"
        r3 = agent.process_message(phone_hi, "फोटो अपलोड नहीं हो रहा है")
        reply3 = r3["response_text"]
        self.assertNotIn("भेजने के लिए बहुत-बहुत धन्यवाद", reply3)
        self.assertIn("चिंता मत कीजिए", reply3)
        self.assertIn("अंदाज़न नाप", reply3)

    def test_cabinate_then_chair_distinct_pricing_and_reset(self):
        """Verify customer switching from cabinet to chair gets distinct chair pricing and net final price."""
        agent = CarpenterAgent(SessionStore())
        phone = "919999900091"

        # Turn 1: Customer asks for cabinet
        r1 = agent.process_message(phone, "cabinate")
        reply1 = r1["response_text"]
        s1 = agent.sessions.get(phone)
        self.assertEqual(s1.project_type, "Custom Storage Cabinet")
        self.assertIn("Custom Storage Cabinet", reply1)
        self.assertIn("1,200", reply1)
        self.assertIn("1,800 per sq. ft.", reply1)

        # Turn 2: Customer asks for chair
        r2 = agent.process_message(phone, "i want chair")
        reply2 = r2["response_text"]
        s2 = agent.sessions.get(phone)
        self.assertEqual(s2.project_type, "Custom Wooden Chairs")
        self.assertIn("Custom Wooden Chairs", reply2)
        self.assertIn("3,500 – ₹6,500 per chair", reply2)
        self.assertNotIn("Dining Table", reply2)
        self.assertNotIn("38,000", reply2)  # NOT the ₹38k dining table!
        self.assertNotIn("per sq. ft.", reply2)  # NOT per sq ft!

        # Turn 3: Customer asks for final price
        r3 = agent.process_message(phone, "what your final price")
        reply3 = r3["response_text"]
        self.assertIn("Custom Wooden Chairs", reply3)
        self.assertIn("3,200 per chair", reply3)
        self.assertIn("4,200 per chair", reply3)
        self.assertNotIn("Dining Table", reply3)
        self.assertNotIn("1,250", reply3)  # NOT cabinet sq ft rate!



    def test_custom_appointment_slot_extraction(self):
        """Verify custom day and time slot extraction preserves user's exact slot across languages."""
        agent = CarpenterAgent(SessionStore())
        phone = "919999900092"

        # Customer chooses Sunday 1:00 PM explicitly
        r1 = agent.process_message(phone, "I want to schedule site visit sunday 1:00 PM")
        s1 = agent.sessions.get(phone)
        self.assertEqual(s1.appointment_slot, "Sunday at 1:00 PM")
        self.assertIn("Sunday at 1:00 PM", r1["response_text"])
        self.assertNotIn("Sunday at 4:00 PM", r1["response_text"])

    def test_post_confirmation_multi_item_inquiries_and_courtesy(self):
        """Verify asking about new furniture pieces after confirmation returns craftsman quotes,
        remembers the booked visit slot, and courtesy closing reflects the exact slot."""
        agent = CarpenterAgent(SessionStore())
        phone = "919999900093"

        # 1. Request visit on Sunday 1:00 PM
        agent.process_message(phone, "I want to schedule site visit sunday 1:00 PM")
        # 2. Provide address -> Confirmed
        r2 = agent.process_message(phone, "gneshplaza B wing, nehrunager,ahmedabad")
        self.assertIn("Booking confirmed", r2["response_text"])
        self.assertIn("Sunday at 1:00 PM", r2["response_text"])

        # 3. Inquire about beds after confirmation
        r3 = agent.process_message(phone, "i want 2 beds king size")
        self.assertIn("Custom Storage Bed", r3["response_text"])
        self.assertIn("45,000", r3["response_text"])
        self.assertIn("Sunday at 1:00 PM", r3["response_text"])
        self.assertNotIn("Yes, certainly! Your visit is confirmed for", r3["response_text"])

        # 4. Inquire about cabinet after confirmation
        r4 = agent.process_message(phone, "and cabinate??")
        self.assertIn("Custom Storage Cabinet", r4["response_text"])
        self.assertIn("1,200", r4["response_text"])
        self.assertIn("Sunday at 1:00 PM", r4["response_text"])
        self.assertNotIn("Yes, certainly! Your visit is confirmed for", r4["response_text"])

        # 5. Ask for final price
        r5 = agent.process_message(phone, "what your final price")
        self.assertIn("Custom Storage Cabinet", r5["response_text"])
        self.assertIn("1,250", r5["response_text"])

        # 6. Courtesy closing
        r6 = agent.process_message(phone, "ok thankyou")
        self.assertIn("Sunday at 1:00 PM", r6["response_text"])
        self.assertNotIn("Saturday at 11:30 AM", r6["response_text"])

    def test_bargaining_followed_by_yes_books_appointment(self):
        """Verify replying 'yes' after a negotiation compromise pitch proceeds to appointment booking
        and does not repeat the negotiation pitch."""
        agent = CarpenterAgent(SessionStore())
        phone = "919999900094"

        agent.process_message(phone, "I want to make 3 sofa")
        r2 = agent.process_message(phone, "my budget is 15000")
        self.assertIn("I respect your budget of *₹15,000*", r2["response_text"])

        r3 = agent.process_message(phone, "yes")
        reply3 = r3["response_text"]
        self.assertNotIn("I respect your budget of *₹15,000*", reply3)
        self.assertIn("home visit", reply3.lower())
        self.assertIn("address", reply3.lower())



    def test_material_and_measurements_not_re_asked(self):
        """Verify that when customer provides material and measurements ('soild teak and 10x4'),
        the agent directly quotes the preferred material and dimensions and never re-asks for them."""
        agent = CarpenterAgent(SessionStore())
        phone = "919999900095"

        # Turn 1: Customer asks to build cabinet
        r1 = agent.process_message(phone, "i want to build a cabinate")
        self.assertIn("Custom Storage Cabinet", r1["response_text"])

        # Turn 2: Customer provides material and dimensions together
        r2 = agent.process_message(phone, "soild teak and 10x4")
        reply2 = r2["response_text"]
        s2 = agent.sessions.get(phone)

        self.assertEqual(s2.dimensions, "10x4")
        self.assertIn("First-Grade Teak (Sagwan)", s2.preferred_materials)
        self.assertIn("40 sq.ft", reply2)
        self.assertIn("Solid Teak", reply2)
        self.assertIn("96,000", reply2)
        self.assertNotIn("What is the approximate size", reply2)
        self.assertNotIn("share these 4 details", reply2)
        self.assertNotIn("Approximate Measurements", reply2)
        self.assertNotIn("Preferred Material", reply2)


    def test_appointment_and_multi_item_inquiries_flow(self):
        """Verify the complete multi-turn flow:
        - Bargaining counter-offer acceptance ('yes')
        - Custom appointment rescheduling ('sunday 1:00 PM')
        - New inquiry while visit requested ('i want 2 beds king size') is not treated as an address
        - Multi-item inquiry ('and cabinate??') is answered with quote
        - Address submission confirms visit with the correct custom slot
        - Courtesy closing reflects the customer's actual confirmed slot."""
        agent = CarpenterAgent(SessionStore())
        phone = "919999900096"

        # 1. Sofa inquiry
        agent.process_message(phone, "I want to make 3 sofa")
        # 2. Budget negotiation
        agent.process_message(phone, "my budget is 15000")
        # 3. Accept visit
        r3 = agent.process_message(phone, "yes")
        self.assertIn("home visit", r3["response_text"].lower())

        # 4. Custom slot
        r4 = agent.process_message(phone, "sunday 1:00 PM")
        self.assertIn("Sunday at 1:00 PM", r4["response_text"])

        # 5. Inquire about beds (must NOT be treated as an address)
        r5 = agent.process_message(phone, "i want 2 beds king size")
        s5 = agent.sessions.get(phone)
        self.assertEqual(s5.project_type, "Custom Storage Bed")
        self.assertNotEqual(s5.site_address, "i want 2 beds king size")
        self.assertIn("Custom Storage Bed", r5["response_text"])
        self.assertIn("King Size", r5["response_text"])
        self.assertNotIn("Booking confirmed", r5["response_text"])

        # 6. Inquire about cabinet
        r6 = agent.process_message(phone, "and cabinate??")
        s6 = agent.sessions.get(phone)
        self.assertEqual(s6.project_type, "Custom Storage Cabinet")
        self.assertIn("Custom Storage Cabinet", r6["response_text"])

        # 7. Submit address
        r7 = agent.process_message(phone, "gneshplaza B wing, nehrunager,ahmedabad")
        s7 = agent.sessions.get(phone)
        self.assertEqual(s7.appointment_status, "confirmed")
        self.assertIn("Booking confirmed", r7["response_text"])
        self.assertIn("Sunday at 1:00 PM", r7["response_text"])
        self.assertIn("gneshplaza B wing", r7["response_text"])

        # 8. Thank you
        r8 = agent.process_message(phone, "ok thankyou")
        self.assertIn("Sunday at 1:00 PM", r8["response_text"])
        self.assertNotIn("Saturday at 11:30 AM", r8["response_text"])


if __name__ == "__main__":
    unittest.main()
