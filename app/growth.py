"""Follow-Up & Business Growth Engine for AI Master Carpenter Assistant.

Manages:
- Automated follow-up rule evaluation (2-hour, 24-hour, 48-hour nurture nudges)
- Post-installation satisfaction check and Google/WhatsApp review requests
- Workshop business growth analytics:
  * Conversion rate (Won vs Lost vs Pipeline)
  * Revenue generated and estimated pipeline value
  * Top Ahmedabad localities and furniture demand breakdown
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any, Dict, List, Optional, Tuple

from app.database import db
from app.crm import crm

logger = logging.getLogger("carpenter.growth")


class GrowthEngine:
    """Enterprise follow-up and business growth analytics for Heritage Woodworks."""

    def __init__(self) -> None:
        self.db = db
        self.crm = crm

    def evaluate_pending_follow_ups(self) -> List[Dict[str, Any]]:
        """Identify leads that are due for a polite craftsman follow-up based on stage & inactivity."""
        now = time.time()
        customers = self.crm.list_customers(limit=500)
        pending: List[Dict[str, Any]] = []

        for c in customers:
            # Skip if human handover is active or deal closed
            if c.get("human_handover") or c.get("lead_status") in ("JOB_WON", "JOB_LOST"):
                continue

            phone = c["phone"]
            stage = c.get("lead_status") or "NEW_ENQUIRY"
            updated_at = float(c.get("updated_at") or c.get("created_at") or now)
            elapsed_hours = (now - updated_at) / 3600.0

            due_rule: Optional[str] = None
            suggested_action: Optional[str] = None

            # Rule 1: 2+ hours after ESTIMATION shared without booking
            if stage == "ESTIMATION" and elapsed_hours >= 2.0:
                due_rule = "ESTIMATION_NUDGE_2H"
                suggested_action = "Offer sample finish swatches and weekend measurement slot"

            # Rule 2: 24+ hours after VISIT_REQUESTED without address/slot confirmation
            elif stage == "VISIT_REQUESTED" and elapsed_hours >= 24.0:
                due_rule = "VISIT_REMINDER_24H"
                suggested_action = "Remind about upcoming Saturday 11:30 AM or Sunday 4:00 PM slot"

            # Rule 3: 48+ hours after QUOTATION_SENT without reply
            elif stage in ("QUOTATION_SENT", "QUOTATION_PENDING") and elapsed_hours >= 48.0:
                due_rule = "VALUE_ENGINEERING_48H"
                suggested_action = "Offer value-engineering material optimizations to match budget"

            # Rule 4: 12+ hours after GREETING or REQUIREMENT_COLLECTION without specs
            elif stage in ("GREETING", "REQUIREMENT_COLLECTION") and elapsed_hours >= 12.0:
                due_rule = "COLLECTION_NURTURE_12H"
                suggested_action = "Ask if they have rough room photos or dimensions"

            if due_rule:
                pending.append({
                    "customer_id": c["id"],
                    "phone": phone,
                    "name": c.get("name") or f"Client {phone[-4:]}",
                    "language": c.get("language") or "en",
                    "locality": c.get("locality") or "Ahmedabad",
                    "project_type": c.get("project_type") or "Custom Woodwork",
                    "stage": stage,
                    "elapsed_hours": round(elapsed_hours, 1),
                    "rule": due_rule,
                    "suggested_action": suggested_action,
                })

        return pending

    def generate_follow_up_message(self, phone: str) -> Dict[str, str]:
        """Craft contextual, warm craftsman follow-up message."""
        c = self.crm.get_customer(phone)
        if not c:
            return {"text": "Namaste! Rajesh Sharma from Heritage Woodworks following up on your custom furniture inquiry. 🪵"}

        name = c.get("name") or ""
        lang = c.get("language") or "en"
        p_type = c.get("project_type") or "woodwork project"
        locality = c.get("locality") or "your area"

        name_part = f" {name} ji" if name and not name.startswith("Client") else " ji"

        if lang == "gu":
            name_part_gu = f" {name}ભાઈ" if name and not name.startswith("Client") else " જી"
            text = (
                f"નમસ્તે{name_part_gu}! 🙏 હું હેરિટેજ વુડવર્ક્સમાંથી રાજેશ શર્મા.\n\n"
                f"તમારા *{p_type}* વિશે કોઈ પ્રશ્ન હોય કે સાગવાન/મરીન પ્લાયના સેમ્પલ જોવા હોય, તો અમે આ શનિવારે કે રવિવારે {locality} બાજુ આવીએ છીએ. "
                f"શું 15 મિનિટની ફ્રી સાઇટ વિઝિટ અનુકૂળ રહેશે? 🪵📐"
            )
        elif lang == "hi":
            text = (
                f"नमस्ते{name_part}! 🙏 मैं हेरिटेज वुडवर्क्स से राजेश शर्मा बोल रहा हूँ।\n\n"
                f"आपके *{p_type}* के सिलसिले में कोई सवाल हो या लकड़ी व लैमिनेट के सैम्पल देखने हों, तो हम इस वीकेंड {locality} में विज़िट के लिए आ रहे हैं। "
                f"क्या शनिवार सुबह 11:30 बजे या रविवार शाम 4:00 बजे 15 मिनट की फ्री नाप विज़િટ रख लें? 📐🪵"
            )
        else:
            first_name = name.split()[0] if name and not name.startswith("Client") else ""
            name_en = f", {first_name}" if first_name else ""
            text = (
                f"Namaste{name_en}! Rajesh Sharma from Heritage Woodworks here. 🪵\n\n"
                f"Just following up regarding your *{p_type}*. We have measurement visits scheduled around {locality} this weekend. "
                f"Would you like our master craftsman to stop by for a quick 15-minute measurement and show you timber & laminate swatches? 📐✨"
            )

        return {"phone": phone, "language": lang, "text": text}

    def get_business_growth_metrics(self) -> Dict[str, Any]:
        """Aggregate actionable business growth metrics from SQLite database."""
        conn = self.db.get_connection()
        cur = conn.cursor()

        # 1. Total leads & stage distribution
        cur.execute("SELECT lead_status, COUNT(*) FROM customers GROUP BY lead_status")
        stage_counts = dict(cur.fetchall())
        total_customers = sum(stage_counts.values())

        # 2. Conversion metrics
        jobs_won = stage_counts.get("JOB_WON", 0)
        jobs_lost = stage_counts.get("JOB_LOST", 0)
        active_pipeline = total_customers - (jobs_won + jobs_lost)
        conversion_rate = round((jobs_won / total_customers * 100), 1) if total_customers > 0 else 0.0

        # 3. Revenue from quotations
        cur.execute("SELECT SUM(total_amount) FROM quotations WHERE status = 'approved'")
        won_revenue_row = cur.fetchone()
        won_revenue = won_revenue_row[0] if won_revenue_row and won_revenue_row[0] else 0

        cur.execute("SELECT SUM(total_amount) FROM quotations WHERE status = 'pending'")
        pipeline_val_row = cur.fetchone()
        pipeline_value = pipeline_val_row[0] if pipeline_val_row and pipeline_val_row[0] else 0

        # 4. Top Ahmedabad localities
        cur.execute(
            """
            SELECT locality, COUNT(*) as cnt
            FROM customers
            WHERE locality IS NOT NULL AND locality != '' AND locality != 'Unspecified'
            GROUP BY locality ORDER BY cnt DESC LIMIT 5
            """
        )
        top_localities = [{"locality": r[0], "inquiries": r[1]} for r in cur.fetchall()]

        # 5. Top Furniture in Demand
        cur.execute(
            """
            SELECT project_type, COUNT(*) as cnt
            FROM customers
            WHERE project_type IS NOT NULL AND project_type != ''
            GROUP BY project_type ORDER BY cnt DESC LIMIT 5
            """
        )
        top_furniture = [{"item": r[0], "count": r[1]} for r in cur.fetchall()]

        return {
            "total_inquiries": total_customers,
            "active_pipeline_leads": active_pipeline,
            "jobs_won": jobs_won,
            "jobs_lost": jobs_lost,
            "conversion_rate_pct": conversion_rate,
            "won_revenue_inr": won_revenue,
            "pipeline_value_inr": pipeline_value,
            "stage_distribution": stage_counts,
            "top_localities": top_localities,
            "top_furniture_demand": top_furniture,
        }

    def generate_marketing_content(
        self,
        category: str = "wardrobe",  # 'wardrobe', 'kitchen', 'dining', 'sofa', 'mandir', 'materials'
        objective: str = "education", # 'education', 'lead_generation', 'festival', 'before_after', 'referral'
        format_type: str = "instagram_post", # 'instagram_post', 'reels_script', 'facebook_post', 'whatsapp_status'
        language: str = "en", # 'en', 'gu', 'hi'
    ) -> Dict[str, Any]:
        """Generate high-converting artisan marketing content for Heritage Woodworks."""
        cat_lower = category.lower()
        cat_title = category.replace("_", " ").title()

        if format_type == "reels_script":
            if language == "gu":
                hook = "શું તમારો કબાટ ૩ વર્ષમાં જ ઝૂકી ગયો? જાણો સાચું પ્લાયવુડ કયું છે!"
                script = (
                    "🎬 *રીલ્સ સ્ક્રિપ્ટ (Reels Script)* 🪵\n"
                    f"🎯 વિષય: {cat_title} માં સાચું મટિરિયલ કેવી રીતે પસંદ કરવું\n\n"
                    "[0:00 - 0:03] હૂક: કેમેરા સામે ૧૮mm મરીન પ્લાય અને MDF બોર્ડ બતાવીને: 'શું તમે જાણો છો કે મોટાભાગના રેડીમેડ ફર્નિચર ૩ વર્ષમાં કેમ બગડી જાય છે?'\n"
                    "[0:03 - 0:15] સમસ્યા: પાણીના લીધે MDF કે પાર્ટિકલ બોર્ડ ફૂલી જાય છે અને સ્ક્રૂ ઢીલા પડી જાય છે.\n"
                    "[0:15 - 0:30] સોલ્યુશન: હેરિટેજ વુડવર્ક્સમાં અમે ફક્ત IS 710 BWP મરીન પ્લાય અને હેટીચ જર્મન હિન્જીસ વાપરીએ છીએ.\n"
                    "[0:30 - 0:45] સીટીએ (Call to Action): 'તમારા ઘર માટે લાઈફટાઈમ ચાલતું કસ્ટમ ફર્નિચર બનાવવું છે? આજે જ બાયોમાં લિંક પર ક્લિક કરી અમદાવાદમાં ફ્રી લેઝર માપણી બુક કરો!'\n\n"
                    "#HeritageWoodworks #AhmedabadCarpentry #BWPMarinePly #CustomFurnitureAhmedabad #InteriorDesignGujarat"
                )
            elif language == "hi":
                hook = "क्या आपकी अलमारी 3 साल में झुक गई? जानिए सही प्लाइवुड की पहचान!"
                script = (
                    "🎬 *रील्स स्क्रिप्ट (Reels Script)* 🪵\n"
                    f"🎯 विषय: {cat_title} के लिए सही मटेरियल की परख\n\n"
                    "[0:00 - 0:03] हुक: कारीगर हाथ में असली सागवान और मरीन प्लाई दिखाते हुए: 'क्या आप जानते हैं कि रेडीमेड फर्नीचर 3-4 साल में क्यों खराब हो जाता है?'\n"
                    "[0:03 - 0:15] समस्या: खराब बोर्ड पानी से फूल जाते हैं और स्क्रू ढीले हो जाते हैं।\n"
                    "[0:15 - 0:30] समाधान: हेरिटेज वुडवर्क्स में हम सिर्फ 100% IS 710 वाटरप्रूफ मरीन प्लाई और हेटीच जर्मन सॉफ्ट-क्लोज़ कब्जे लगाते हैं।\n"
                    "[0:30 - 0:45] कॉल टू एक्शन: 'अहमदाबाद में अपने घर के लिए लाइफटाइम मजबूत फर्नीचर बनवाने के लिए बायो में दिए लिंक पर क्लिक करें और फ्री नाप विज़िट बुक करें!'\n\n"
                    "#HeritageWoodworks #AhmedabadInteriors #ModularKitchenAhmedabad #SolidTeak #CarpentryArtisan"
                )
            else:
                hook = "Why your ready-made wardrobe sags in 3 years — and what master carpenters use instead!"
                script = (
                    "🎬 *Instagram Reel Script* 🪵\n"
                    f"🎯 Topic: Crafting durable {cat_title}\n\n"
                    "[0:00 - 0:03] Visual Hook: Close-up of warped particle board vs solid 18mm BWP Marine Plywood. 'Don't let cheap boards ruin your dream home.'\n"
                    "[0:03 - 0:15] The Trap: Low-cost modular stores use compressed sawdust that swells with a single splash of water.\n"
                    "[0:15 - 0:30] Master Joinery: At Heritage Woodworks (Ahmedabad), every joint is crafted with calibrated IS 710 Marine Ply and genuine Hettich German soft-close fittings.\n"
                    "[0:30 - 0:45] Call to Action: 'Renovating your home in Ahmedabad? DM us or tap the link in bio for a complimentary 15-minute laser measurement visit with wood swatches!'\n\n"
                    "#HeritageWoodworks #AhmedabadWoodworking #BWPMarinePlywood #HettichHardware #CustomWardrobe"
                )
            return {"title": f"Reels Script: {cat_title}", "hook": hook, "content": script, "language": language}

        elif format_type == "whatsapp_status":
            if language == "gu":
                text = (
                    "🪵 *હેરિટેજ વુડવર્ક્સ & જોઈનરી — અમદાવાદ* ✨\n\n"
                    f"તાજેતરમાં વસ્ત્રાપુર ખાતે તૈયાર કરેલ ૧૮mm BWP મરીન પ્લાય અને ૧mm એન્ટી-સ્ક્રેચ લેમિનેટ સાથે *{cat_title}*!\n\n"
                    "• ૧૦૦% વોટરપ્રૂફ મરીન ગ્રેડ બોડી\n"
                    "• હેટીચ જર્મન સોફ્ટ-ક્લોઝ ફિટિંગ્સ\n"
                    "• વર્કશોપ-ડાયરેક્ટ પારદર્શક ભાવ\n\n"
                    "તમારા ઘરનું ફર્નિચર પ્લાન કરી રહ્યા છો? ફ્રી લેઝર માપણી માટે અમને અહીં જ રિપ્લાય કરો! 📲 917600099774"
                )
            elif language == "hi":
                text = (
                    "🪵 *हेरिटेज वुडवर्क्स — अहमदाबाद* ✨\n\n"
                    f"हाल ही में वस्त्रपुर साइट पर तैयार किया गया 18mm IS 710 मरीन प्लाई और 1mm एंटी-स्क्रैच लैमिनेट में *{cat_title}*!\n\n"
                    "• 100% वाटरप्रूफ मजबूत मरीन प्लाई\n"
                    "• हेटीच जर्मन सॉफ्ट-क्लोज़ कब्जे\n"
                    "• बिना बिचौलियों के सीधा वर्कशॉप रेट\n\n"
                    "फ्री नाप विज़िट और सैंपल देखने के लिए इसी नंबर पर 'HI' लिखकर भेजें! 📲 917600099774"
                )
            else:
                text = (
                    "🪵 *Heritage Woodworks & Joinery — Ahmedabad* ✨\n\n"
                    f"Recently handcrafted in Vastrapur: Bespoke *{cat_title}* with 18mm IS 710 BWP Marine Ply & 1mm Anti-Scratch Laminate!\n\n"
                    "• Termite-resistant & boiling-water-proof structure\n"
                    "• Authentic Hettich German soft-close fittings\n"
                    "• Workshop-direct transparent pricing with zero middleman markup\n\n"
                    "Planning furniture for your home? Reply right here on WhatsApp to arrange a free 15-minute measurement visit! 📲 917600099774"
                )
            return {"title": f"WhatsApp Status: {cat_title}", "content": text, "language": language}

        else: # Standard Instagram / Facebook Post
            if language == "gu":
                text = (
                    f"📸 *નવો પ્રોજેક્ટ: કસ્ટમ {cat_title} (અમદાવાદ)* 🪵✨\n\n"
                    "ઘરનું ફર્નિચર એ માત્ર લાકડું નથી, પેઢીઓ સુધી ટકનારી કારીગરી છે. "
                    "હેરિટેજ વુડવર્ક્સમાં અમે દરેક જોઈન્ટ ચૂલ-સાંધા પદ્ધતિથી અને ૧૦૦% સીઝન્ડ લાકડામાંથી બનાવીએ છીએ.\n\n"
                    "✅ *વિશેષતાઓ:*\n"
                    "• ૧૮mm IS 710 BWP મરીન પ્લાય (બોઇલિંગ વોટરપ્રૂફ)\n"
                    "• ૧mm એન્ટી-સ્ક્રેચ પ્રીમિયમ લેમિનેટ / PU ઇટાલિયન પોલિશ\n"
                    "• હેટીચ જર્મન સોફ્ટ-ક્લોઝ હિન્જીસ\n"
                    "• ૧૦ થી ૨૫ વર્ષની મજબૂતીની ખાતરી\n\n"
                    "📍 સરનામું: નેહરુનગર, સેટેલાઇટ, બોડકદેવ, પ્રહલાદ નગર અને સમગ્ર અમદાવાદ.\n"
                    "💬 ફ્રી લેઝર માપણી અને અસલી વુડ સેમ્પલ્સ માટે DM કરો અથવા WhatsApp કરો: 917600099774.\n\n"
                    "#AhmedabadCarpentry #HeritageWoodworks #GujaratiInteriors #ModularKitchen #SolidTeakWood"
                )
            elif language == "hi":
                text = (
                    f"📸 *नया प्रोजेक्ट: कस्टम {cat_title} (अहमदाबाद)* 🪵✨\n\n"
                    "घर का फर्नीचर सिर्फ दिखावा नहीं, पीढ़ियों तक चलने वाली मजबूती होना चाहिए। "
                    "हेरिटेज वुडवर्क्स में हम हर पीस 100% सीजन की हुई लकड़ी और वाटरप्रूफ मरीन प्लाई से बनाते हैं।\n\n"
                    "✅ *इस प्रोजेक्ट की खासियतें:*\n"
                    "• 18mm IS 710 BWP मरीन प्लाई (उबलते पानी में भी सुरक्षित)\n"
                    "• 1mm एंटी-स्क्रैच लैमिनेट / 4-कोट PU इटैलियन पॉलिश\n"
                    "• हेटीच जर्मन सॉफ्ट-क्लोज़ हार्डवेयर\n"
                    "• सीधा वर्कशॉप का पारदर्शी रेट, कोई छिपा हुआ खर्च नहीं\n\n"
                    "📍 सर्विस: नेहरू नगर, वस्त्रपुर, बोपल, गोता, प्रहलाद नगर और पूरा अहमदाबाद।\n"
                    "💬 फ्री नाप विज़िट और मटेरियल सैंपल के लिए DM करें या WhatsApp करें: 917600099774.\n\n"
                    "#HeritageWoodworks #AhmedabadInteriors #SolidTeak #ModularWardrobe #CustomCarpentry"
                )
            else:
                text = (
                    f"📸 *Artisan Showcase: Bespoke {cat_title} Handcrafted in Ahmedabad* 🪵✨\n\n"
                    "True woodwork is an art of patience and integrity. When you commission a piece with Heritage Woodworks, you get generational joinery built to endure Ahmedabad's harsh summers and humid monsoons.\n\n"
                    "✅ *Engineering Highlights:*\n"
                    "• 18mm IS 710 BWP Marine Plywood Carcass (certified 72-hr boiling water proof)\n"
                    "• 1mm Anti-Scratch High-Pressure Laminate with 2mm Machine Edge Banding\n"
                    "• Hettich German soft-close hinges tested for 100,000 cycles\n"
                    "• Transparent turnkey workshop rates with zero middleman commission\n\n"
                    "📍 Serving Satellite, Vastrapur, Bodakdev, Bopal, Gota, and all across Ahmedabad.\n"
                    "💬 DM us or WhatsApp +91-76000-99774 for a complimentary 15-minute laser measurement visit with wood swatches!\n\n"
                    "#HeritageWoodworks #AhmedabadArchitecture #CustomWoodwork #ModularFurniture #MadeInAhmedabad"
                )
            return {"title": f"Social Post: {cat_title}", "content": text, "language": language}

    def get_weekly_content_calendar(self) -> List[Dict[str, Any]]:
        """Return a structured 7-day marketing schedule for workshop social media."""
        return [
            {
                "day": "Monday",
                "focus": "Customer Education",
                "topic": "Plywood vs MDF vs HDHMR: Which board should you choose for your bedroom wardrobe?",
                "format": "Carousel / Educational Post",
                "recommended_language": "Gujarati / English",
                "goal": "Build credibility & educate first-time homeowners"
            },
            {
                "day": "Tuesday",
                "focus": "Behind The Scenes (Workshop Craft)",
                "topic": "How master carpenters cut traditional mortise & tenon joints in solid seasoned teak wood.",
                "format": "Reels Video / Behind-the-Scenes Photo",
                "recommended_language": "Hindi / Hinglish",
                "goal": "Highlight artisan skill & zero-compromise joinery"
            },
            {
                "day": "Wednesday",
                "focus": "Material Comparison",
                "topic": "1mm Laminate vs 4-Coat PU Polish vs Natural Veneer: Look, Durability & Cost Breakdown.",
                "format": "Visual Infographic / Facebook Post",
                "recommended_language": "English / Gujarati",
                "goal": "Help undecided buyers choose finish tiers"
            },
            {
                "day": "Thursday",
                "focus": "Modular Kitchen Spotlight",
                "topic": "Why under-sink cabinets MUST use IS 710 BWP Marine Plywood, not commercial board.",
                "format": "Reels Script / WhatsApp Status",
                "recommended_language": "Hindi / English",
                "goal": "High-value modular kitchen inquiries"
            },
            {
                "day": "Friday",
                "focus": "Before & After Transformation",
                "topic": "Bare 10x10 wall transformed into a floor-to-ceiling 3-door wardrobe in Prahlad Nagar.",
                "format": "Before & After Slide / Carousel",
                "recommended_language": "Gujarati / English",
                "goal": "Showcase real Ahmedabad home transformations"
            },
            {
                "day": "Saturday",
                "focus": "Weekend Site Visits Invitation",
                "topic": "Visiting Satellite & Bodakdev this weekend! Book a free 15-min laser measurement visit.",
                "format": "WhatsApp Status / Story",
                "recommended_language": "Gujarati / Hindi",
                "goal": "Fill Saturday & Sunday visit slots"
            },
            {
                "day": "Sunday",
                "focus": "Customer Review & Artisan Pride",
                "topic": "What a happy homeowner from Vastrapur says about their custom solid Sheesham dining table.",
                "format": "Testimonial Quote + Photo",
                "recommended_language": "English / Hindi",
                "goal": "Social proof & word-of-mouth referrals"
            }
        ]


# Global singleton
growth_engine = GrowthEngine()
