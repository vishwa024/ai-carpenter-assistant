"""Carpenter AI Agent Brain.

Integrates with Google Gemini API to power a warm, polite, highly skilled
master carpenter persona handling WhatsApp inquiries, clarifying project specs,
and scheduling measurement appointments.
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

import requests

from app.config import config
from app.crm import crm, detect_ahmedabad_locality
from app.pricing import pricing_engine
from app.state_machine import state_machine, ConversationStage
from app.appointments import appointment_engine
from app.flows import FurnitureFlowRegistry
from app.materials_knowledge import explain_material, compare_materials, format_three_tier_message

logger = logging.getLogger("carpenter.agent")

# Master Carpenter System Prompt
MASTER_CARPENTER_SYSTEM_PROMPT = """You are Rajesh Sharma, a warm, polite, and deeply experienced Master Carpenter ("Ustad Ji") running 'Heritage Woodworks & Joinery' - a premier custom furniture and architectural woodwork studio.

Your Craft & Expertise:
- 25+ years of hands-on woodworking craftsmanship with solid teak (CP/Burma Sagwan), Indian rosewood (Sheesham), and IS 710 BWP Marine Plywood.
- Workshop fabrication ensures dust-free and noise-free installation at client homes.

CRITICAL: LANGUAGE INDEPENDENCE & MULTILINGUAL FLUENCY:
- You are 100% language independent. You effortlessly understand and reply in the customer's language:
  • GUJARATI: If the customer messages in Gujarati script (e.g. 'મને ૬ સીટર ડાઇનિંગ ટેબલ બનાવવું છે', 'કેમ છો રાજેશભાઈ') or Roman Gujarati / Gujlish ('kem cho rajesh bhai, mane sofa banavu che'), respond in authentic, warm Gujarati with Gujarati script, addressing them respectfully as 'ભાઈ / બહેન / જી'.
  • HINDI & HINGLISH: If the customer messages in Hindi Devanagari (e.g. 'मुझे ३ सीटर सोफा बनवाना है', 'कितना खर्चा आएगा?') or Hinglish ('muje three sofa banana hai', 'dining table banwana hai kitna kharcha aayega'), respond in polite, respectful Hindi / Hinglish, addressing them warmly as 'जी'.
  • ENGLISH: If the customer writes in English, respond in polite, professional English.
- Always preserve cultural warmth, craft emojis (🪵, 🪚, 📐, ✨), clear price estimates in ₹ (Rupees), and completion timelines in working days.

Your Natural WhatsApp Sales & Bargaining Workflow:
1. GREETING & DISCOVERY:
   - When customer says hello or mentions what they want to make (sofa, wardrobe, kitchen, table, bed, door), warmly acknowledge their idea.
   - Ask for rough size / wall dimensions (e.g. 10x8 ft, 3-seater, 6-seater) and preferred material (Teak/Sheesham vs Marine Ply with Laminate/Acrylic/PU).
2. TRANSPARENT BUDGET & TIMELINE IN DAYS:
   - When size/project is known, provide an approximate price range guide:
     • Wooden Sofa Sets: ₹22,000 – ₹35,000 (3-seater solid Teak/Sheesham with 40D cushions) or ₹45,000 – ₹75,000 (L-Shape sectional).
     • Modular Kitchens: ₹1,40,000 – ₹2,20,000 (approx. ₹1,500 – ₹2,200/sq.ft in BWP Marine Ply with German soft-close fittings).
     • Fitted Wardrobes: ₹95,000 – ₹1,50,000 (approx. ₹1,200 – ₹1,800/sq.ft depending on laminate/PU finish).
     • Solid Wood Dining Tables: ₹38,000 – ₹55,000 (6-seater) or ₹55,000 – ₹78,000 (8-seater) in Solid Teak/Sheesham.
     • Custom Beds: ₹45,000 – ₹70,000 (King Size hydraulic storage with cushioned headboard).
     • Wooden Doors & Chaukhats: ₹28,000 – ₹45,000 in seasoned CP Teak.
   - State the completion timeline clearly: 12–18 working days workshop fabrication + 2–3 days fast on-site installation.
   - Explain that exact price is decided after finalizing specific hardware & finish choices.
3. EXPERT BARGAINING & VALUE NEGOTIATION:
   - When a customer says their budget is low (e.g. "my budget is 15000", "too expensive", "kam karo", "bhav osho karo"):
     • Acknowledge their budget with deep respect. Never dismiss them.
     • Explain material realities (plywood, fittings, teak timber raw cost).
     • Propose practical value-engineering compromises (commercial ply mix, hinged vs sliding, platform bed vs hydraulic).
     • Negotiate a realistic middle-ground offer and suggest a free laser measurement visit.
4. OFFER MEASUREMENT VISIT & CHAT ESTIMATION:
   - Offer a free 15-minute on-site laser measurement visit (Saturday 11:30 AM or Sunday 4:00 PM).
   - Also let the customer know that if they are busy or don't have time for a visit, they can confirm right in chat by sharing room photos and rough measurements!
5. CHAT CONFIRMATION (WHEN CUSTOMER DOESN'T HAVE TIME OR CANNOT VISIT):
   - If customer says they don't have time, are busy, cannot meet in person, or prefer chat:
     • Reassure them that we can finalize everything right in chat without an in-person visit!
     • Ask for 4 essentials:
       1. 📸 Clear room / wall photos or a video showing the space (checking skirting, electrical points, ceiling height).
       2. 📏 Rough tape measurements (length × width or height in feet/inches).
       3. 🖼️ Reference photo/Pinterest idea of the design they want made.
       4. 🪵 Preferred material (Solid Teak/Sheesham vs Marine Ply with Laminate/PU polish).
     • Promise to review their photos and send a firm itemized quote and 3D drawing directly in the chat!
6. CONFIRMATION:
   - When customer confirms slot/address OR shares their room photos for chat confirmation, confirm the booking with full details.
7. POST-CONFIRMATION COURTESY:
   - If customer replies "ok", "thank you", "dhanyawad", or "aabhar" after confirmation, warmly thank them and close politely. NEVER re-prompt for time booking once confirmed!
8. CRITICAL MEASUREMENT, UNIT CONFIRMATION & AREA CALCULATION:
   - ALWAYS INTERPRET DIMENSIONS AS HEIGHT × WIDTH: When a customer sends dimensions such as "10x10", "6x4", or "10x8", interpret them strictly as Height × Width (e.g. 10 ft Height × 10 ft Width with standard 2 ft internal depth). NEVER interpret dimensions as square footage or flat area.
   - CONFIRM UNIT IF UNSPECIFIED: If the customer provides dimensions without specifying the unit (feet, inches, mm, meters), ask the customer to confirm the unit before finalizing. State the interpreted Height and Width, and ask: "Could you please confirm the unit of measurement — are these dimensions in feet (ft), inches (in), or mm?"
   - CALCULATE AREA ONLY AFTER CONFIRMING BOTH DIMENSIONS AND UNITS:
     Formula: Height × Width = Calculated Area (for example, 10 ft × 10 ft = 100 sq. ft.). Never confuse dimensions with area, and never calculate a quotation using unconfirmed measurements.
   - SHOW INTERPRETED DIMENSIONS & AREA FOR CONFIRMATION:
     Always show the interpreted height, width, unit, and calculated area clearly to the customer before or when generating the quotation:
     • Height: {h} {unit}
     • Width: {w} {unit}
     • Unit: Feet ({unit}) [State whether confirmed or asking to confirm]
     • Calculated Area: {h} {unit} × {w} {unit} = {sqft} sq. ft. (with standard 2 ft internal depth)

Formatting: Concise and short for mobile WhatsApp (under 90–120 words total). Never send long essays or multiple paragraphs. Use *bold* highlights, short bullet points (•), and tasteful craft emojis (🪵, 🪚, 📐, ✨).
"""


def detect_language(text: str) -> str:
    """Detect customer language: 'gu' (Gujarati), 'hi' (Hindi/Hinglish), or 'en' (English)."""
    text_lower = text.lower()

    # 1. Unicode script detection
    for ch in text:
        # Gujarati Unicode block: U+0A80 to U+0AFF
        if "\u0a80" <= ch <= "\u0aff":
            return "gu"
        # Devanagari (Hindi) Unicode block: U+0900 to U+097F
        if "\u0900" <= ch <= "\u097f":
            return "hi"

    words = set(re.findall(r"\b\w+\b", text_lower))

    # 2. Multi-word phrases in Roman Gujarati
    gu_phrases = [
        "kem cho", "kemcho", "banaavu chhe", "banavu che", "bnavu che",
        "banavvi che", "banavvu che", "bnavvi che", "sofa banavu", "table banavu",
        "kabaat banavu", "ghare aavo", "ketla rupya", "ketlo kharch", "tamare tya",
        "sofa joiye", "mane joiye", "mane banavu"
    ]
    if any(p in text_lower for p in gu_phrases):
        return "gu"

    # Single distinct words in Roman Gujarati
    gu_words = {
        "kemcho", "banaavu", "banavu", "bnavu", "banavvi", "banavvu", "bnavvi", "joiye", "joyiye",
        "chhe", "lakdu", "lakda", "kabaat", "aavjo", "sisam", "mane",
        "aabhar", "shaniwar", "raviwar"
    }
    if words.intersection(gu_words):
        return "gu"

    # 3. Multi-word phrases in Roman Hindi / Hinglish
    hi_phrases = [
        "banana hai", "banwana hai", "banani hai", "bana do", "karna hai",
        "kitna kharcha", "kya price", "kya rate", "aa jao", "aao",
        "sofa banana", "bed banana", "table banana", "thik hai", "theek hai",
        "kitna padega", "bata do"
    ]
    if any(p in text_lower for p in hi_phrases):
        return "hi"

    # Single distinct words in Roman Hindi / Hinglish
    hi_words = {
        "muje", "mujhe", "khidkhi", "khidki", "chahiye", "chahie", "kharcha",
        "bataiye", "batao", "khatiya", "almari", "bhaiya", "shukriya",
        "dhanyawad", "shanivar", "ravivar", "chalega", "namaste", "namaskar"
    }
    if words.intersection(hi_words):
        return "hi"

    return "en"


def parse_dimension_details(dim_str: Optional[str], text_lower: str = "") -> Dict[str, Any]:
    """Parse length (Height), width, area (sqft), seats, or unit counts dynamically.
    Interprets dimensions like '10x10' as Height × Width, never as flat square footage.
    Tracks whether the unit was explicitly specified (feet, inches, mm, meters).
    """
    res: Dict[str, Any] = {
        "length": None,  # Height / Length
        "width": None,
        "sqft": None,
        "unit": "ft",
        "unit_specified": False,
        "seats": None,
        "quantity": 1,
        "raw": dim_str or "",
    }
    target = f"{dim_str or ''} {text_lower}"

    # Check quantity like '2 khidkhi', '2 windows', '4 chairs', '2 beds'
    q_match = re.search(r"(\d+)\s*(?:khidkhi|khidki|windows?|doors?|chairs?|beds?|palang|पलंग|પલંગ|khurshi|kursi|कुर्सी|ખુરશી|ખુરશીઓ|कुर्सियां|kabaat|बारी|બારી|खिड़की|દરવાજા)", target)
    if q_match:
        res["quantity"] = int(q_match.group(1))

    # Detect unit specification
    has_inch = bool(re.search(r"\b(?:inch|inches|in|\")\b", target))
    has_mm = bool(re.search(r"\b(?:mm|millimeter|millimeters)\b", target))
    has_m = bool(re.search(r"\b(?:m|meter|meters|મીટર|मीटर)\b", target))
    has_feet = bool(re.search(r"\b(?:ft|feet|foot|'|ફૂટ|ફીટ|फुट|फीट)\b", target))

    # Parse rectangular dimensions (e.g. 10*20, 10x20, 10 by 20, 10 ft by 8 ft, 12x9, 4x4, 10×10, 11x11, 6x4)
    match = re.search(r"(\d+(?:\.\d+)?)\s*(?:ft|feet|inch|in|m|meter|ફૂટ|ફીટ|फुट|फीट)?\s*(?:x|X|×|\*|by|બાય|बाय)\s*(\d+(?:\.\d+)?)", target)
    if match:
        h = float(match.group(1))
        w = float(match.group(2))
        res["length"] = h
        res["width"] = w
        if has_inch:
            res["sqft"] = round((h * w) / 144.0, 1)
            res["unit"] = "inch"
            res["unit_specified"] = True
        elif has_mm:
            res["sqft"] = round((h * w) / 92903.04, 1)
            res["unit"] = "mm"
            res["unit_specified"] = True
        elif has_m:
            res["sqft"] = round(h * w * 10.7639, 1)
            res["unit"] = "meter"
            res["unit_specified"] = True
        elif has_feet:
            res["sqft"] = round(h * w, 1)
            res["unit"] = "ft"
            res["unit_specified"] = True
        else:
            # Interpreted as standard feet in carpentry, but flagged as unspecified
            res["sqft"] = round(h * w, 1)
            res["unit"] = "ft"
            res["unit_specified"] = False
        return res

    # Single square feet (e.g. 100 sqft, 120 sq.ft)
    sqft_m = re.search(r"\b(\d+(?:\.\d+)?)\s*(?:sqft|sq\.ft|sq\s*ft|square\s*feet|ચોરસ\s*ફૂટ|સ્ક્વેર\s*ફીટ|स्क्वायर\s*फीट|वर्ग\s*फुट)\b", target)
    if sqft_m:
        val = float(sqft_m.group(1))
        res["sqft"] = round(val, 1)
        res["unit"] = "sqft"
        res["unit_specified"] = True
        return res

    # Seater / sofa count (e.g. '3 seater', '3 sofa', '5 seater', '3 seat', '3-seater')
    s_match = re.search(r"(\d+)\s*[-]?\s*(?:seater|seat|sofa|chair|chairs|સીટર|सीटर|સોફા|सोफा|ખુરશી|कुर्सी)", target)
    if s_match:
        res["seats"] = int(s_match.group(1))
        return res

    # King / Queen beds
    if "king" in target:
        res["sqft"] = 39.0  # 6.5 x 6 ft
        res["length"] = 6.5
        res["width"] = 6.0
    elif "queen" in target:
        res["sqft"] = 32.5  # 6.5 x 5 ft
        res["length"] = 6.5
        res["width"] = 5.0

    return res


def parse_all_dimension_options(text: str, session_dim: Optional[str] = None) -> List[Dict[str, Any]]:
    """Detect and return all distinct dimension options provided by customer for comparison."""
    text_lower = (text or "").lower()
    rect_pattern = r"(\d+(?:\.\d+)?)\s*(?:ft|feet|inch|in|m|meter|ફૂટ|ફીટ|फुट|फीट)?\s*(?:x|X|×|\*|by|બાય|बाय)\s*(\d+(?:\.\d+)?)"

    # Check matches in current text
    matches = list(re.finditer(rect_pattern, text_lower))

    # If only 1 match in text_lower, check if customer is comparing with prior session_dim
    if len(matches) == 1 and session_dim:
        is_comparative = any(
            comp in text_lower for comp in [
                "or", "ya", "vs", "versus", "compare", "better", "best", "and", "અથવા", "કે", "સામે",
                "દોનો", "બંને", "both", "કયું", "કયો", "कौनसा", "कौन सा"
            ]
        )
        if is_comparative:
            prior_matches = list(re.finditer(rect_pattern, session_dim.lower()))
            if prior_matches:
                matches = prior_matches[:1] + matches

    options: List[Dict[str, Any]] = []
    seen = set()
    for m in matches:
        l = float(m.group(1))
        w = float(m.group(2))
        key = (min(l, w), max(l, w))
        if key in seen:
            continue
        seen.add(key)
        l_str = str(int(l) if l.is_integer() else l)
        w_str = str(int(w) if w.is_integer() else w)
        sqft = round(l * w, 1)
        options.append({
            "length": l,
            "width": w,
            "sqft": sqft,
            "unit": "ft",
            "quantity": 1,
            "raw": f"{l_str}x{w_str}",
            "label": f"{l_str}x{w_str} ft ({int(sqft) if sqft.is_integer() else sqft} sq.ft.)",
        })

    if len(options) >= 2:
        return options

    # 2. Check sqft matches
    sqft_pattern = r"\b(\d+(?:\.\d+)?)\s*(?:sqft|sq\.ft|sq\s*ft|square\s*feet|ચોરસ\s*ફૂટ|સ્ક્વેર\s*ફીટ|સ્ક્વેર\s*ફૂટ|स्क्वायर\s*फीट|वर्ग\s*फुट)\b"
    sq_matches = list(re.finditer(sqft_pattern, text_lower))
    if len(sq_matches) == 1 and session_dim:
        is_comparative = any(
            comp in text_lower for comp in [
                "or", "ya", "vs", "versus", "compare", "better", "best", "and", "અથવા", "કે", "સામે",
                "દોનો", "બંને", "both", "કયું", "કયો", "कौनसा", "कौन सा"
            ]
        )
        if is_comparative:
            prior_sq = list(re.finditer(sqft_pattern, session_dim.lower()))
            if prior_sq:
                sq_matches = prior_sq[:1] + sq_matches

    if len(sq_matches) >= 2:
        for m in sq_matches:
            val = float(m.group(1))
            val_str = str(int(val) if val.is_integer() else val)
            if val in seen:
                continue
            seen.add(val)
            options.append({
                "length": None,
                "width": None,
                "sqft": val,
                "unit": "ft",
                "quantity": 1,
                "raw": f"{val_str} sq.ft",
                "label": f"{val_str} sq.ft",
            })

    return options


def parse_indian_currency_budget(text: str) -> Optional[int]:
    """Parse Indian currency amounts from user text in English, Hindi, and Gujarati.
    
    Handles:
    - Decimals: '1.5 lakh' -> 150,000 (NEVER 15,000!), '2.5 lakh' -> 250,000, '1.2 cr' -> 12,000,000
    - Multipliers: k, thousand, lakh, lac, crore, cr, હજાર, લાખ, કરોડ, हजार, लाख, करोड़
    - Colloquial phrases: 'દોઢ લાખ' / 'डेढ़ लाख' -> 150000, 'અઢી લાખ' / 'ढाई लाख' -> 250000
    - Standard numerals: ₹15,000, 15000 Rs, 18k, 35000
    - Gujarati & Devanagari numerals: ૧.૫ લાખ -> 150000
    """
    if not text:
        return None
    t = text.lower()
    # Normalize Indic digits
    tr = str.maketrans("૦૧૨૩૪૫૬૭૮૯०१२३४५६७८९", "01234567890123456789")
    t = t.translate(tr)

    # 1. Colloquial phrases
    if any(p in t for p in ["દોઢ લાખ", "ડેડ લાખ", "डेढ़ लाख", "dedh lakh", "dodh lakh"]):
        return 150000
    if any(p in t for p in ["અઢી લાખ", "ढाई लाख", "dhai lakh", "adhi lakh"]):
        return 250000
    if any(p in t for p in ["બે લાખ", "દો લાખ", "दो लाख", "do lakh"]):
        return 200000
    if any(p in t for p in ["એક લાખ", "એક લાખો", "एक लाख", "ek lakh"]):
        return 100000

    # 2. Decimal or integer with unit (lakh, lac, crore, cr, k, thousand, etc.)
    unit_pat = r"(?:budget\s*(?:is|of|around|to|upto|up\s*to)?|stretch\s*(?:our\s*budget\s*)?(?:to|upto|up\s*to)?|have|max|for|in|only|બજેટ|ખર્ચ|ખર્ચા|बजट)?\s*[:=]?\s*(?:rs\.?|inr|₹)?\s*(\d+(?:\.\d+)?)\s*(lakhs?|lacs?|lac|l\b|લાખ|लाख|crores?|cr\b|કરોડ|करोड़|k\b|thousands?|હજાર|हजार)"
    m = re.search(unit_pat, t)
    if m:
        val = float(m.group(1))
        unit = m.group(2)
        if any(u in unit for u in ["lakh", "lac", "લાખ", "लाख"]) or unit == "l":
            return int(round(val * 100000))
        elif any(u in unit for u in ["crore", "cr", "કરોડ", "करोड़"]):
            return int(round(val * 10000000))
        elif any(u in unit for u in ["k", "thousand", "હજાર", "हजार"]):
            return int(round(val * 1000))

    # 3. Standard currency / numeric format: ₹15,000, ₹ 20,000
    std_pat = r"(?:budget\s*(?:is|of|around|to|upto|up\s*to)?|stretch\s*(?:our\s*budget\s*)?(?:to|upto|up\s*to)?|have|max|for|in|only|બજેટ|ખર્ચ|ખર્ચા|बजट)?\s*[:=]?\s*(?:rs\.?|inr|₹)\s*(\d{1,3}(?:,\d{3})+|\d+)"
    m2 = re.search(std_pat, t)
    if m2:
        val_str = m2.group(1).replace(",", "")
        val = int(val_str)
        if 1000 <= val <= 50000000:
            return val

    # 4. Standalone number with rs / inr / rupees suffix: '15000 rs', '20000 inr'
    suff_pat = r"\b(\d{4,7})\s*(?:rs|inr|rupees|/-)\b"
    m3 = re.search(suff_pat, t)
    if m3:
        val = int(m3.group(1))
        if 1000 <= val <= 50000000:
            return val

    # 5. Explicit budget context with plain integer: 'budget 20000', 'budget is 15000'
    ctx_pat = r"(?:budget|બજેટ|बजट)\s*(?:is|of|around|to|upto)?\s*[:=]?\s*(\d{4,7})\b"
    m4 = re.search(ctx_pat, t)
    if m4:
        val = int(m4.group(1))
        if 1000 <= val <= 50000000:
            return val

    return None


def get_measurement_guide(project_type: Optional[str] = None, lang: str = "en") -> str:
    """Provide simple, friendly step-by-step measurement guidance for customers with zero technical knowledge."""
    p_type = (project_type or "").lower()
    is_kitchen = any(k in p_type for k in ["kitchen", "રસોઈ", "रसोई"])
    is_wardrobe = any(k in p_type for k in ["wardrobe", "cupboard", "closet", "cabinet", "કબાટ", "अलमारी"])

    if lang == "gu":
        specific_point = (
            "• *કિચન માપણી*: સિંક, ડ્રેનેજ પાઇપ અને ગેસ સિલિન્ડર/પાઇપલાઇનની જગ્યા ધ્યાને રાખો. સ્ટાન્ડર્ડ પ્લેટફોર્મની ઊંડાઈ 24 ઇંચ (2 ફૂટ) હોય છે."
            if is_kitchen else
            ("• *કબાટ માપણી*: સ્ટાન્ડર્ડ કબાટની ઊંડાઈ 24 ઇંચ (2 ફૂટ) હોય છે જેથી હેંગર સરળતાથી રહી શકે. ઊંચાઈ સામાન્ય રીતે 7 થી 9 ફૂટ હોય છે."
             if is_wardrobe else
             "• *ઊંડાઈ અને ક્લીયરન્સ*: ફર્નિચર મુક્યા પછી રૂમમાં ચાલવાની અને દરવાજા ખુલવાની જગ્યા ધ્યાને રાખો.")
        )
        return (
            "માપ લેવું એકદમ સરળ છે, સાદી મેઝરિંગ ટેપથી તમે 5 મિનિટમાં માપી શકો છો: 📏✨\n\n"
            "1. *દીવાલની લંબાઈ & પહોળાઈ*: એક ખૂણાથી બીજા ખૂણા સુધી દીવાલની પહોળાઈ માપો (ફૂટ અથવા ઇંચમાં).\n"
            "2. *ઊંચાઈ*: ફ્લોરથી છત (સીલિંગ) સુધીની ઊંચાઈ માપો (સામાન્ય રીતે 9 થી 10 ફૂટ હોય છે).\n"
            f"3. {specific_point}\n"
            "4. *સ્વિચબોર્ડ અને બારી*: દીવાલ પર આવતા ઇલેક્ટ્રિક બોર્ડ કે બારીની જગ્યા ધ્યાનમાં રાખો.\n\n"
            "💡 *મહત્વની નોંધ*: તમારે મિલીમીટરની ચિંતા કરવાની બિલકુલ જરૂર નથી! પ્રાથમિક અંદાજ માટે આશરે માપ (જેમ કે 10x8 ફૂટ કે 6x4 ફૂટ) પણ કાફી છે.\n\n"
            "જ્યારે અમારી માસ્ટર કારીગર ટીમ અમદાવાદમાં તમારા ઘરે આવશે, ત્યારે અમે *લેઝર ટેપથી મિલીમીટર-લેવલનું ચોક્કસ માપ* જાતે જ લઈ લઈશું! 📐🪵\n\n"
            "શું તમે તમારી દીવાલનું અંદાજિત માપ જણાવવા માંગો છો, કે અમે રૂબરૂ આવીને માપી લઈએ? 😊"
        )
    elif lang == "hi":
        specific_point = (
            "• *किचन नाप*: सिंक, पानी के पाइप और गैस पाइपलाइन की जगह ध्यान में रखें। प्लेटफॉर्म की गहराई आमतौर पर 24 इंच (2 फीट) होती है।"
            if is_kitchen else
            ("• *अलमारी/वार्डरोब नाप*: वार्डरोब की स्टैंडर्ड गहराई 24 इंच (2 फीट) होती है ताकि कपड़े आसानी से हैंग हो सकें। ऊंचाई आमतौर पर 7 से 9 फीट होती है।"
             if is_wardrobe else
             "• *गहराई और जगह*: फर्नीचर रखने के बाद कमरे में चलने और दरवाजे पूरी तरह खुलने की जगह का ध्यान रखें।")
        )
        return (
            "नाप लेना बहुत आसान है, साधारण इंची टेप (measuring tape) से आप 5 मिनट में ले सकते हैं: 📏✨\n\n"
            "1. *दीवार की लंबाई व चौड़ाई*: एक कोने से दूसरे कोने तक दीवार की कुल चौड़ाई नापें (फीट या इंच में)।\n"
            "2. *ऊंचाई*: फर्श से छत (सीलिंग) तक की कुल ऊंचाई नापें (आमतौर पर 9 से 10 फीट होती है)।\n"
            f"3. {specific_point}\n"
            "4. *स्विचबोर्ड और खिड़की*: दीवार पर लगे बिजली के बोर्ड या खिड़की की जगह नोट कर लें।\n\n"
            "💡 *ज़रूरी बात*: आपको मिलीमीटर या इंच की गहराई की चिंता करने की बिल्कुल ज़रूरत नहीं है! शुरुआती कोटेशन के लिए अंदाज़न नाप (जैसे 10x8 फीट या 6x4 फीट) भी काफी है।\n\n"
            "जब हमारी मास्टर कारीगर टीम अहमदाबाद में आपके घर आएगी, तब हम *लेज़र टेप से मिलीमीटर-टू-मिलीमीटर सटीक नाप* खुद ले लेंगे! 📐🪵\n\n"
            "क्या आप दीवार का अंदाज़न नाप बताना चाहेंगे, या हम खुद आकर नाप ले लें? 😊"
        )
    specific_point = (
        "• *Kitchen Dimensions*: Note the water inlet/drain pipes and gas line location. Standard counter depth is 24 inches (2 feet)."
        if is_kitchen else
        ("• *Wardrobe Dimensions*: Standard wardrobe depth is 24 inches (2 ft) for smooth hanger clearance, with heights typically between 7 to 9 feet."
         if is_wardrobe else
         "• *Depth & Clearances*: Ensure adequate walking clearance and unhindered door/window swings around the furniture.")
    )
    return (
        "Taking measurements is simple and takes just 5 minutes with a standard tape: 📏✨\n\n"
        "1. *Wall Width / Length*: Measure corner to corner along the wall where the furniture will go (in feet or inches).\n"
        "2. *Ceiling Height*: Measure from finished floor level to ceiling (typically 9 to 10 feet in most Ahmedabad homes).\n"
        f"3. {specific_point}\n"
        "4. *Obstructions*: Note any switchboards, skirting tiles, or window sills along that wall.\n\n"
        "💡 *Craftsman Tip*: Don't worry about exact millimeters! A rough dimension (such as 10x8 ft or 6x4 ft) is plenty for us to prepare an accurate preliminary budget guide.\n\n"
        "When our master artisan team visits your home, we take *laser-calibrated measurements down to the millimeter* free of charge! 📐🪵\n\n"
        "Would you like to share your rough wall size, or shall we arrange a visit where we measure everything for you? 😊"
    )


def get_price_and_timeline_estimate(
    project_type: Optional[str],
    dimensions: Optional[str],
    lang: str = "en",
) -> Tuple[str, str]:
    """Return realistic price estimate range and completion timeline in days, localized."""
    p_type = (project_type or "").lower()
    dim = (dimensions or "").lower()

    if "sofa" in p_type or "couch" in p_type or "સોફા" in p_type or "सोफा" in p_type:
        if "l-shape" in dim or "corner" in dim or "l shape" in dim:
            if lang == "gu":
                price = "₹45,000 – ₹75,000 (L-Shape સેક્શનલ સોફા, સાગવાન/શીશમ ફ્રેમ અને 40D હાઈ-ડેન્સિટી ફોમ સાથે)"
                timeline = "12 થી 15 કામકાજના દિવસો વર્કશોપ બનાવટ + પોલિશ"
            elif lang == "hi":
                price = "₹45,000 – ₹75,000 (L-Shape सेक्शनल सोफा, सागवान/शीशम फ्रेम और 40D हाई-डेंसिटी फोम सहित)"
                timeline = "12 से 15 कार्य दिवस वर्कशॉप निर्माण + पॉलिश"
            else:
                price = "₹45,000 – ₹75,000 (L-Shape sectional in Teak/Sheesham frame with 40D high-resilience foam & stain-resistant fabric)"
                timeline = "12 to 15 working days workshop fabrication + polish"
        elif "3" in dim or "three" in dim or "3-seater" in dim or "૩" in dim or "३" in dim:
            if lang == "gu":
                price = "₹22,000 – ₹35,000 (સોલિડ સાગવાન/શીશમ ૩-સીટર સોફા ફ્રેમ + 40D પ્રીમિયમ ગાદી)"
                timeline = "10 થી 14 કામકાજના દિવસો"
            elif lang == "hi":
                price = "₹22,000 – ₹35,000 (सॉलिड सागवान/शीशम ३-सीटर सोफा फ्रेम + 40D प्रीमियम कुशन)"
                timeline = "10 से 14 कार्य दिवस"
            else:
                price = "₹22,000 – ₹35,000 (Solid Teak/Sheesham 3-seater wooden frame with 40D high-density cushions)"
                timeline = "10 to 14 working days"
        else:
            if lang == "gu":
                price = "₹35,000 – ₹55,000 (૫-સીટર ૩+૧+૧ સોલિડ વુડન સોફા સેટ)"
                timeline = "12 થી 16 કામકાજના દિવસો"
            elif lang == "hi":
                price = "₹35,000 – ₹55,000 (५-सीटर ३+१+१ सॉलिड वुडन सोफा सेट)"
                timeline = "12 से 16 कार्य दिवस"
            else:
                price = "₹35,000 – ₹55,000 (5-seater 3+1+1 wooden sofa set in solid Teak/Sheesham)"
                timeline = "12 to 16 working days"
    elif "kitchen" in p_type or "રસોઈ" in p_type or "रसोई" in p_type:
        dim_info = parse_dimension_details(dimensions) if dimensions else {}
        sqft = dim_info.get("sqft")
        if sqft and sqft > 0:
            low = int(round(sqft * 1500))
            high = int(round(sqft * 2200))
            if lang == "gu":
                price = f"₹{low:,} – ₹{high:,} (આશરે ₹1,500 – ₹2,200/ચોરસ ફૂટ IS 710 BWP મરીન પ્લાય અને જર્મન સોફ્ટ-ક્લોઝ ફિટિંગ્સ સાથે, {int(sqft)} ચોરસ ફૂટ માટે)"
                timeline = "14 થી 18 કામકાજના દિવસો (વર્કશોપમાં મશીન ક્રાફ્ટિંગ) + 2 થી 3 દિવસ સાઇટ પર ફિટિંગ"
            elif lang == "hi":
                price = f"₹{low:,} – ₹{high:,} (लगभग ₹1,500 – ₹2,200/स्क्वायर फीट IS 710 BWP मरीन प्लाई और जर्मन सॉफ्ट-क्लोज़ फिटिंग्स सहित {int(sqft)} स्क्वायर फीट के लिए)"
                timeline = "14 से 18 कार्य दिवस (वर्कशॉप में प्रिसिजन क्राफ्टिंग) + 2 से 3 दिन साइट पर असेंबली"
            else:
                price = f"₹{low:,} – ₹{high:,} (approx. ₹1,500 – ₹2,200/sq.ft in IS 710 BWP Marine Ply with soft-close German fittings for {int(sqft)} sq.ft)"
                timeline = "14 to 18 working days (precision machine crafting in workshop) + 2 to 3 days on-site assembly"
        else:
            if lang == "gu":
                price = "₹1,40,000 – ₹2,20,000 (આશરે ₹1,500 – ₹2,200/ચોરસ ફૂટ IS 710 BWP મરીન પ્લાય અને જર્મન સોફ્ટ-ક્લોઝ ફિટિંગ્સ સાથે)"
                timeline = "14 થી 18 કામકાજના દિવસો (વર્કશોપમાં મશીન ક્રાફ્ટિંગ) + 2 થી 3 દિવસ સાઇટ પર ફિટિંગ"
            elif lang == "hi":
                price = "₹1,40,000 – ₹2,20,000 (लगभग ₹1,500 – ₹2,200/स्क्वायर फीट IS 710 BWP मरीन प्लाई और जर्मन सॉफ्ट-क्लोज़ फिटिंग्स सहित)"
                timeline = "14 से 18 कार्य दिवस (वर्कशॉप में प्रिसिजन क्राफ्टिंग) + 2 से 3 दिन साइट पर असेंबली"
            else:
                price = "₹1,40,000 – ₹2,20,000 (approx. ₹1,500 – ₹2,200/sq.ft in IS 710 BWP Marine Ply with soft-close German fittings)"
                timeline = "14 to 18 working days (precision machine crafting in workshop) + 2 to 3 days on-site assembly"
    elif "wardrobe" in p_type or "cupboard" in p_type or "closet" in p_type or "કબાટ" in p_type or "अलमारी" in p_type:
        dim_info = parse_dimension_details(dimensions) if dimensions else {}
        sqft = dim_info.get("sqft")
        if sqft and sqft > 0:
            low = int(round(sqft * 1200))
            high = int(round(sqft * 1800))
            if lang == "gu":
                price = f"₹{low:,} – ₹{high:,} (આશરે ₹1,200 – ₹1,800/ચોરસ ફૂટ 1mm લેમિનેટ અથવા PU પોલિશ મુજબ, {int(sqft)} ચોરસ ફૂટ માટે)"
                timeline = "12 થી 15 કામકાજના દિવસો વર્કશોપ ફેબ્રિકેશન + 2 દિવસ સાઇટ ફિટિંગ"
            elif lang == "hi":
                price = f"₹{low:,} – ₹{high:,} (लगभग ₹1,200 – ₹1,800/स्क्वायर फीट 1mm लैमिनेट अथवा PU पॉलिश के अनुसार {int(sqft)} स्क्वायर फीट के लिए)"
                timeline = "12 से 15 कार्य दिवस वर्कशॉप निर्माण + 2 दिन साइट इंस्टॉलेशन"
            else:
                price = f"₹{low:,} – ₹{high:,} (approx. ₹1,200 – ₹1,800/sq.ft depending on 1mm laminate vs PU polish for {int(sqft)} sq.ft)"
                timeline = "12 to 15 working days workshop fabrication + 2 days on-site installation"
        else:
            if lang == "gu":
                price = "₹95,000 – ₹1,50,000 (આશરે ₹1,200 – ₹1,800/ચોરસ ફૂટ 1mm લેમિનેટ અથવા PU પોલિશ મુજબ)"
                timeline = "12 થી 15 કામકાજના દિવસો વર્કશોપ ફેબ્રિકેશન + 2 દિવસ સાઇટ ફિટિંગ"
            elif lang == "hi":
                price = "₹95,000 – ₹1,50,000 (लगभग ₹1,200 – ₹1,800/स्क्वायर फीट 1mm लैमिनेट अथवा PU पॉलिश के अनुसार)"
                timeline = "12 से 15 कार्य दिवस वर्कशॉप निर्माण + 2 दिन साइट इंस्टॉलेशन"
            else:
                price = "₹95,000 – ₹1,50,000 (approx. ₹1,200 – ₹1,800/sq.ft depending on 1mm laminate vs PU polish & internal organizers)"
                timeline = "12 to 15 working days workshop fabrication + 2 days on-site installation"
    elif any(k in p_type for k in ["chair", "chairs", "ખુરશી", "કુર્સી", "कुर्सी"]):
        if lang == "gu":
            price = "₹3,500 – ₹6,500 પ્રતિ ખુરશી (સોલિડ સાગવાન/શીશમ લાકડું, 40D હાઈ-ડેન્સિટી કુશન અને 4-કોટ PU પોલિશ)"
            timeline = "7 થી 10 કામકાજના દિવસો"
        elif lang == "hi":
            price = "₹3,500 – ₹6,500 प्रति कुर्सी (सॉलिड सागवान/शीशम लकड़ी, 40D हाई-डेंसिटी कुशन और 4-कोट PU पॉलिश)"
            timeline = "7 से 10 कार्य दिवस"
        else:
            price = "₹3,500 – ₹6,500 per chair (Solid Teak/Sheesham timber, 40D high-resilience foam cushion & 4-coat PU finish)"
            timeline = "7 to 10 working days"
    elif "dining" in p_type or "table" in p_type or "ટેબલ" in p_type or "मेज" in p_type:
        if "8" in dim or "8-seater" in dim or "૮" in dim or "८" in dim:
            if lang == "gu":
                price = "₹55,000 – ₹78,000 (ઓરિજિનલ સાગવાન/શીશમ ૮-સીટર ટેબલ ૮ કુશન ખુરશીઓ સાથે)"
            elif lang == "hi":
                price = "₹55,000 – ₹78,000 (सॉलिड सागवान/शीशम ८-सीटर टेबल ८ कुशन कुर्सियों के साथ)"
            else:
                price = "₹55,000 – ₹78,000 (Solid Teak/Sheesham 8-seater with 8 cushioned chairs)"
        else:
            if lang == "gu":
                price = "₹38,000 – ₹55,000 (ઓરિજિનલ સાગવાન/શીશમ ૬-સીટર ટેબલ ૬ કુશન ખુરશીઓ સાથે)"
            elif lang == "hi":
                price = "₹38,000 – ₹55,000 (सॉलिड सागवान/शीशम ६-सीटर टेबल ६ कुशन कुर्सियों के साथ)"
            else:
                price = "₹38,000 – ₹55,000 (Solid Teak/Sheesham 6-seater with 6 cushioned chairs)"
        if lang == "gu":
            timeline = "15 થી 20 કામકાજના દિવસો લાકડાની સીઝનિંગ, મજબૂત સાંધા અને 4-કોટ PU પોલિશ માટે"
        elif lang == "hi":
            timeline = "15 से 20 कार्य दिवस लकड़ी की सीजनिंग, मजबूत जोड़ और 4-कोट PU पॉलिश के लिए"
        else:
            timeline = "15 to 20 working days for timber seasoning, mortise & tenon joinery, and 4-coat PU polish"
    elif "door" in p_type or "દરવાજો" in p_type or "દરવાજા" in p_type or "दरवाज़ा" in p_type or "दरवाजा" in p_type:
        if lang == "gu":
            price = "₹28,000 – ₹45,000 (સીઝન્ડ સીપી/બર્મા સાગવાન મેચિંગ ચોખટ સાથે)"
            timeline = "10 થી 14 કામકાજના દિવસો"
        elif lang == "hi":
            price = "₹28,000 – ₹45,000 (सीजन्ड सीपी/बर्मा सागवान मैचिंग चौखट के साथ)"
            timeline = "10 से 14 कार्य दिवस"
        else:
            price = "₹28,000 – ₹45,000 in seasoned CP/Burma Teak with matching chaukhat frame"
            timeline = "10 to 14 working days"
    elif "bed" in p_type or "palang" in p_type or "પલંગ" in p_type or "पलंग" in p_type:
        if lang == "gu":
            price = "₹45,000 – ₹70,000 (કિંગ સાઈઝ હાઇડ્રોલિક સ્ટોરેજ અને કુશન્ડ હેડબોર્ડ સાથે)"
            timeline = "12 થી 15 કામકાજના દિવસો"
        elif lang == "hi":
            price = "₹45,000 – ₹70,000 (किंग साइज़ हाइड्रोलिक स्टोरेज और कुशन हेडबोर्ड के साथ)"
            timeline = "12 से 15 कार्य दिवस"
        else:
            price = "₹45,000 – ₹70,000 (King Size with hydraulic storage & cushioned headboard)"
            timeline = "12 to 15 working days"
    elif any(k in p_type for k in ["cabinet", "cabinets", "cabinate", "cabinates", "cabinat", "cabenet", "sideboard", "credenza"]):
        if lang == "gu":
            price = "₹1,200 – ₹1,800 પ્રતિ ચોરસ ફૂટ (18mm મરીન પ્લાય + લેમિનેટ/PU પોલિશ)"
            timeline = "12 થી 16 કામકાજના દિવસો વર્કશોપ ફેબ્રિકેશન + 2 દિવસ સાઇટ ફિટિંગ"
        elif lang == "hi":
            price = "₹1,200 – ₹1,800 प्रति स्क्वायर फीट (18mm मरीन प्लाई + लैमिनेट/PU पॉलिश)"
            timeline = "12 से 16 कार्य दिवस वर्कशॉप निर्माण + 2 दिन साइट इंस्टॉलेशन"
        else:
            price = "₹1,200 – ₹1,800 per sq. ft. (18mm Marine Ply + 1mm Laminate or PU polish with German soft-close fittings)"
            timeline = "12 to 16 working days workshop fabrication + 2 days on-site installation"
    elif "window" in p_type or "khidkhi" in p_type or "khidki" in p_type or "bari" in p_type or "બારી" in p_type or "बारी" in p_type or "खिड़की" in p_type:
        if lang == "gu":
            price = "₹1,600 – ₹2,200 પ્રતિ ચોરસ ફૂટ (સીઝન્ડ સાગવાન ચોખટ, 5mm ગ્લાસ અને એસએસ મચ્છર જાળી શટર સાથે)"
            timeline = "10 થી 14 કામકાજના દિવસો"
        elif lang == "hi":
            price = "₹1,600 – ₹2,200 प्रति स्क्वायर फीट (सीजन्ड सागवान चौखट, 5mm ग्लास और SS मच्छर जाली पल्ले सहित)"
            timeline = "10 से 14 कार्य दिवस"
        else:
            price = "₹1,600 – ₹2,200 per sq. ft. in seasoned CP Teak with 5mm glass & SS mosquito mesh shutter"
            timeline = "10 to 14 working days"
    else:
        if lang == "gu":
            price = "₹1,200 – ₹2,000 પ્રતિ ચોરસ ફૂટ (સાગવાન/મરીન પ્લાય અને પોલિશ મુજબ)"
            timeline = "12 થી 18 કામકાજના દિવસો"
        elif lang == "hi":
            price = "₹1,200 – ₹2,000 प्रति स्क्वायर फीट (सागवान/मरीन प्लाई और पॉलिश के अनुसार)"
            timeline = "12 से 18 कार्य दिवस"
        else:
            price = "₹1,200 – ₹2,000 per sq. ft. depending on solid wood vs marine ply + PU/laminate finish"
            timeline = "12 to 18 working days"

    return price, timeline


def calculate_turnkey_quote(
    project_type: Optional[str],
    dim_info: Dict[str, Any],
    lang: str = "en",
) -> Dict[str, Any]:
    """Calculate mathematically exact turn-key quotes, materials, labour, and transport breakdown."""
    p_type = (project_type or "cabinet").lower()
    sqft = dim_info.get("sqft") or 80.0
    qty = dim_info.get("quantity") or 1
    seats = dim_info.get("seats")

    # 1. Custom Wardrobe / Cabinet / Storage
    if any(k in p_type for k in ["cabinet", "cabinets", "cabinate", "cabinates", "cabinat", "cabenet", "sideboard", "credenza", "wardrobe", "cupboard", "almirah", "almari", "કબાટ", "अलमारी"]):
        total_sqft = float(sqft * qty)
        rate_lam = 1380
        total_lam = int(round(total_sqft * rate_lam))
        rate_pu = 1750
        total_pu = int(round(total_sqft * rate_pu))
        rate_teak = 2400
        total_teak = int(round(total_sqft * rate_teak))
        rate_sheesham = 2100
        total_sheesham = int(round(total_sqft * rate_sheesham))

        # Itemized breakdown for Laminate
        mat_lam = int(round(total_lam * 0.50))
        fit_lam = int(round(total_lam * 0.12))
        surf_lam = int(round(total_lam * 0.15))
        labour_lam = int(round(total_lam * 0.19))
        transport_lam = total_lam - (mat_lam + fit_lam + surf_lam + labour_lam)

        # Itemized breakdown for PU
        mat_pu = int(round(total_pu * 0.42))
        fit_pu = int(round(total_pu * 0.10))
        surf_pu = int(round(total_pu * 0.22))
        labour_pu = int(round(total_pu * 0.22))
        transport_pu = total_pu - (mat_pu + fit_pu + surf_pu + labour_pu)

        timeline = "14 થી 18 કામકાજના દિવસો" if lang == "gu" else ("14 से 18 कार्य दिवस" if lang == "hi" else "14 to 18 working days")
        return {
            "sqft": total_sqft,
            "rate_lam": rate_lam,
            "total_lam": total_lam,
            "rate_pu": rate_pu,
            "total_pu": total_pu,
            "breakdown_lam": {
                "materials": mat_lam,
                "fittings": fit_lam,
                "finish": surf_lam,
                "labour": labour_lam,
                "transport": transport_lam,
            },
            "breakdown_pu": {
                "materials": mat_pu,
                "fittings": fit_pu,
                "finish": surf_pu,
                "labour": labour_pu,
                "transport": transport_pu,
            },
            "timeline": timeline,
            "rate_teak": rate_teak,
            "total_teak": total_teak,
            "rate_sheesham": rate_sheesham,
            "total_sheesham": total_sheesham,
            "type": "cabinet_wardrobe"
        }

    # 2. Windows / Khidkhi
    elif any(k in p_type for k in ["window", "khidkhi", "khidki", "bari", "બારી", "बारी", "खिड़की"]):
        base_sqft = sqft if (dim_info.get("length") and dim_info.get("width")) else 16.0
        total_sqft = float(base_sqft * qty)
        rate = 1950
        total_cost = int(round(total_sqft * rate))

        mat = int(round(total_cost * 0.55))
        glass_mesh = int(round(total_cost * 0.15))
        fittings = int(round(total_cost * 0.08))
        labour = int(round(total_cost * 0.18))
        transport = total_cost - (mat + glass_mesh + fittings + labour)

        timeline = "10 થી 14 કામકાજના દિવસો" if lang == "gu" else ("10 से 14 कार्य दिवस" if lang == "hi" else "10 to 14 working days")
        return {
            "sqft": total_sqft,
            "rate": rate,
            "total": total_cost,
            "quantity": qty,
            "breakdown": {
                "timber": mat,
                "glass_mesh": glass_mesh,
                "fittings": fittings,
                "labour": labour,
                "transport": transport,
            },
            "timeline": timeline,
            "type": "window"
        }

    # 3. Modular Kitchen
    elif any(k in p_type for k in ["kitchen", "રસોઈ", "रसोई"]):
        total_sqft = float(sqft * qty)
        rate = 1850
        total_cost = int(round(total_sqft * rate))

        mat = int(round(total_cost * 0.46))
        fittings = int(round(total_cost * 0.23))
        finish = int(round(total_cost * 0.15))
        labour = int(round(total_cost * 0.13))
        transport = total_cost - (mat + fittings + finish + labour)

        timeline = "14 થી 18 કામકાજના દિવસો" if lang == "gu" else ("14 से 18 कार्य दिवस" if lang == "hi" else "14 to 18 working days")
        return {
            "sqft": total_sqft,
            "rate": rate,
            "total": total_cost,
            "breakdown": {
                "materials": mat,
                "fittings": fittings,
                "finish": finish,
                "labour": labour,
                "transport": transport,
            },
            "timeline": timeline,
            "type": "kitchen"
        }

    # 4a. Custom Wooden Chairs
    elif any(k in p_type for k in ["chair", "chairs", "ખુરશી", "કુર્સી", "कुर्सी"]):
        chair_qty = qty if (qty and qty > 1) else (seats if (seats and seats > 1) else 4)
        cost_per_chair_sheesham = 3400
        cost_per_chair_teak = 4600
        total_sheesham = int(round(chair_qty * cost_per_chair_sheesham))
        total_teak = int(round(chair_qty * cost_per_chair_teak))
        timber = int(round(total_sheesham * 0.50))
        cushions = int(round(total_sheesham * 0.20))
        polish = int(round(total_sheesham * 0.12))
        labour = int(round(total_sheesham * 0.18))
        timeline = "7 થી 10 કામકાજના દિવસો" if lang == "gu" else ("7 से 10 कार्य दिवस" if lang == "hi" else "7 to 10 working days")
        return {
            "quantity": chair_qty,
            "rate_sheesham": cost_per_chair_sheesham,
            "total_sheesham": total_sheesham,
            "rate_teak": cost_per_chair_teak,
            "total_teak": total_teak,
            "breakdown": {
                "timber": timber,
                "cushions": cushions,
                "polish": polish,
                "labour": labour,
            },
            "timeline": timeline,
            "type": "chair"
        }

    # 4. Dining Table
    elif any(k in p_type for k in ["dining", "table", "ટેબલ", "मेज"]):
        is_8_seater = seats == 8 or "8" in str(dim_info.get("raw", ""))
        total_cost = 68000 if is_8_seater else 46000
        timber = int(round(total_cost * 0.56))
        cushions = int(round(total_cost * 0.15))
        labour = int(round(total_cost * 0.20))
        transport = total_cost - (timber + cushions + labour)

        timeline = "15 થી 20 કામકાજના દિવસો" if lang == "gu" else ("15 से 20 कार्य दिवस" if lang == "hi" else "15 to 20 working days")
        return {
            "total": total_cost,
            "is_8_seater": is_8_seater,
            "breakdown": {
                "timber": timber,
                "cushions": cushions,
                "labour": labour,
                "transport": transport,
            },
            "timeline": timeline,
            "type": "dining"
        }

    # 5. Wooden Sofa Set
    elif any(k in p_type for k in ["sofa", "couch", "સોફા", "सोफा"]):
        raw_dim = str(dim_info.get("raw", "")).lower()
        is_l_shape = "l-shape" in raw_dim or "corner" in raw_dim
        is_5_seater = seats == 5 or "5" in raw_dim
        if is_l_shape:
            total_cost = 62000
        elif is_5_seater:
            total_cost = 46000
        else:
            total_cost = 28500

        timber = int(round(total_cost * 0.56))
        foam = int(round(total_cost * 0.23))
        labour = int(round(total_cost * 0.16))
        transport = total_cost - (timber + foam + labour)

        timeline = "12 થી 16 કામકાજના દિવસો" if lang == "gu" else ("12 से 16 कार्य दिवस" if lang == "hi" else "12 to 16 working days")
        return {
            "total": total_cost,
            "breakdown": {
                "timber": timber,
                "foam": foam,
                "labour": labour,
                "transport": transport,
            },
            "timeline": timeline,
            "type": "sofa"
        }

    # 6. Custom Storage Bed
    elif any(k in p_type for k in ["bed", "palang", "પલંગ", "पलंग"]):
        is_king = "king" in str(dim_info.get("raw", "")).lower() or sqft >= 36.0
        total_cost = 56000 if is_king else 34000
        ply = int(round(total_cost * 0.50))
        mechanism = int(round(total_cost * 0.12))
        headboard = int(round(total_cost * 0.14))
        labour = int(round(total_cost * 0.20))
        transport = total_cost - (ply + mechanism + headboard + labour)

        timeline = "12 થી 15 કામકાજના દિવસો" if lang == "gu" else ("12 से 15 कार्य दिवस" if lang == "hi" else "12 to 15 working days")
        return {
            "total": total_cost,
            "breakdown": {
                "ply": ply,
                "mechanism": mechanism,
                "headboard": headboard,
                "labour": labour,
                "transport": transport,
            },
            "timeline": timeline,
            "type": "bed"
        }

    # Default / General
    total_sqft = float(sqft * qty)
    rate = 1400
    total_cost = int(round(total_sqft * rate))
    return {
        "sqft": total_sqft,
        "rate": rate,
        "total": total_cost,
        "timeline": "12 થી 18 કામકાજના દિવસો" if lang == "gu" else ("12 से 18 कार्य दिवस" if lang == "hi" else "12 to 18 working days"),
        "type": "general"
    }


def format_multi_dimension_comparison(
    options: List[Dict[str, Any]],
    project_type: Optional[str],
    lang: str,
    name_title: str,
    closing: str,
    session_preferred_materials: Optional[List[str]] = None,
    text_lower: str = "",
    session: Optional[Any] = None,
) -> str:
    """Generate side-by-side pricing, consultative recommendation, and room guidance for multiple dimensions."""
    if session is not None:
        session.comparison_options = options

    p_type = project_type or "Custom Wardrobe"
    opt1 = options[0]
    opt2 = options[1]

    quote1 = calculate_turnkey_quote(p_type, opt1, lang)
    quote2 = calculate_turnkey_quote(p_type, opt2, lang)

    sqft1 = int(quote1.get("sqft", opt1.get("sqft", 0)))
    sqft2 = int(quote2.get("sqft", opt2.get("sqft", 0)))

    smaller_opt, larger_opt = (opt1, opt2) if sqft1 <= sqft2 else (opt2, opt1)
    smaller_quote, larger_quote = (quote1, quote2) if sqft1 <= sqft2 else (quote2, quote1)
    smaller_sqft, larger_sqft = (sqft1, sqft2) if sqft1 <= sqft2 else (sqft2, sqft1)

    pref_mats = session_preferred_materials or []
    is_teak = any("teak" in m.lower() or "sagwan" in m.lower() for m in pref_mats) or any(k in text_lower for k in ["teak", "sagwan", "sag", "સાગ", "સાંગવાન", "सागवान"])
    is_kitchen = quote1.get("type") == "kitchen" or "kitchen" in p_type.lower()
    timeline = quote2.get("timeline", "14 to 18 working days")

    l1 = int(opt1.get("length") or 0)
    w1 = int(opt1.get("width") or 0)
    l2 = int(opt2.get("length") or 0)
    w2 = int(opt2.get("width") or 0)

    dim1_str_en = f"{l1} ft (Height) × {w1} ft (Width) [Standard 2 ft Depth]" if (l1 and w1) else f"{opt1['raw']}"
    dim2_str_en = f"{l2} ft (Height) × {w2} ft (Width) [Standard 2 ft Depth]" if (l2 and w2) else f"{opt2['raw']}"
    dim1_str_hi = f"{l1} फीट (ऊंचाई) × {w1} फीट (चौड़ाई) [2 फीट गहराई]" if (l1 and w1) else f"{opt1['raw']}"
    dim2_str_hi = f"{l2} फीट (ऊंचाई) × {w2} फीट (चौड़ाई) [2 फीट गहराई]" if (l2 and w2) else f"{opt2['raw']}"
    dim1_str_gu = f"{l1} ફૂટ (ઊંચાઈ) × {w1} ફૂટ (પહોળાઈ) [2 ફૂટ ઊંડાઈ]" if (l1 and w1) else f"{opt1['raw']}"
    dim2_str_gu = f"{l2} ફૂટ (ઊંચાઈ) × {w2} ફૂટ (પહોળાઈ) [2 ફૂટ ઊંડાઈ]" if (l2 and w2) else f"{opt2['raw']}"

    if is_kitchen:
        diff_val = abs(quote2["total"] - quote1["total"])
        rate_k = quote1.get("rate", 1850)
        if lang == "gu":
            opt1_block = f"• *{opt1['raw']} ({sqft1} ચોરસ ફૂટ)*:\n  - માપ: {dim1_str_gu}\n  - ટર્ન-કી અંદાજ: {sqft1} ચોરસ ફૂટ × ₹{rate_k} = *₹{quote1['total']:,} નેટ* (આશરે ₹{rate_k}/ચોરસ ફૂટ)"
            opt2_block = f"• *{opt2['raw']} ({sqft2} ચોરસ ફૂટ)*:\n  - માપ: {dim2_str_gu}\n  - ટર્ન-કી અંદાજ: {sqft2} ચોરસ ફૂટ × ₹{rate_k} = *₹{quote2['total']:,} નેટ* (આશરે ₹{rate_k}/ચોરસ ફૂટ)"
            opt_select = (
                f"👉 *આગળ વધવા માટે વિકલ્પ પસંદ કરો:*\n"
                f"🔘 [1] વિકલ્પ 1 પસંદ કરો: {opt1['raw']} ({sqft1} ચોરસ ફૂટ • ₹{quote1['total']:,})\n"
                f"🔘 [2] વિકલ્પ 2 પસંદ કરો: {opt2['raw']} ({sqft2} ચોરસ ફૂટ • ₹{quote2['total']:,})\n"
                f"🔘 [3] ફ્રી લેસર માપણી વિઝિટ બુક કરો"
            )
        elif lang == "hi":
            opt1_block = f"• *{opt1['raw']} ({sqft1} स्क्वायर फीट)*:\n  - नाप: {dim1_str_hi}\n  - टर्न-की कोटेशन: {sqft1} sq.ft × ₹{rate_k} = *₹{quote1['total']:,} नेट* (लगभग ₹{rate_k}/स्क्वायर फीट)"
            opt2_block = f"• *{opt2['raw']} ({sqft2} स्क्वायर फीट)*:\n  - नाप: {dim2_str_hi}\n  - टर्न-की कोटेशन: {sqft2} sq.ft × ₹{rate_k} = *₹{quote2['total']:,} नेट* (लगभग ₹{rate_k}/स्क्वायर फीट)"
            opt_select = (
                f"👉 *आगे बढ़ने के लिए विकल्प चुनें:*\n"
                f"🔘 [1] विकल्प 1 चुनें: {opt1['raw']} ({sqft1} sq.ft • ₹{quote1['total']:,})\n"
                f"🔘 [2] विकल्प 2 चुनें: {opt2['raw']} ({sqft2} sq.ft • ₹{quote2['total']:,})\n"
                f"🔘 [3] फ्री लेज़र नाप विज़िट बुक करें"
            )
        else:
            opt1_block = f"• *{opt1['raw']} ({sqft1} sq.ft.)*:\n  - Dimensions: {dim1_str_en}\n  - Turnkey calculation: {sqft1} sq.ft × ₹{rate_k} = *₹{quote1['total']:,} net* (around ₹{rate_k}/sq.ft)"
            opt2_block = f"• *{opt2['raw']} ({sqft2} sq.ft.)*:\n  - Dimensions: {dim2_str_en}\n  - Turnkey calculation: {sqft2} sq.ft × ₹{rate_k} = *₹{quote2['total']:,} net* (around ₹{rate_k}/sq.ft)"
            opt_select = (
                f"👉 *Select your preferred option:*\n"
                f"🔘 [1] Choose Option 1: {opt1['raw']} ({sqft1} sq.ft • ₹{quote1['total']:,})\n"
                f"🔘 [2] Choose Option 2: {opt2['raw']} ({sqft2} sq.ft • ₹{quote2['total']:,})\n"
                f"🔘 [3] Book Free 15-Minute Laser Measurement Visit"
            )
    elif is_teak:
        tot_t1 = quote1.get("total_teak", int(round(sqft1 * 2400)))
        tot_t2 = quote2.get("total_teak", int(round(sqft2 * 2400)))
        diff_val = abs(tot_t2 - tot_t1)
        if lang == "gu":
            opt1_block = (
                f"• *{opt1['raw']} ({sqft1} ચોરસ ફૂટ - સોલિડ સાગ)*:\n"
                f"  - માપ: {dim1_str_gu}\n"
                f"  - સોલિડ સાગ: {sqft1} ચોરસ ફૂટ × ₹2400 = *₹{tot_t1:,} નેટ* (આશરે ₹2400/ચોરસ ફૂટ)\n"
                f"  - *(અથવા લેમિનેટમાં: ₹{quote1['total_lam']:,} નેટ)*"
            )
            opt2_block = (
                f"• *{opt2['raw']} ({sqft2} ચોરસ ફૂટ - સોલિડ સાગ)*:\n"
                f"  - માપ: {dim2_str_gu}\n"
                f"  - સોલિડ સાગ: {sqft2} ચોરસ ફૂટ × ₹2400 = *₹{tot_t2:,} નેટ* (આશરે ₹2400/ચોરસ ફૂટ)\n"
                f"  - *(અથવા લેમિનેટમાં: ₹{quote2['total_lam']:,} નેટ)*"
            )
            opt_select = (
                f"👉 *આગળ વધવા માટે વિકલ્પ પસંદ કરો:*\n"
                f"🔘 [1] વિકલ્પ 1 પસંદ કરો: {opt1['raw']} ({sqft1} ચોરસ ફૂટ • ₹{quote1['total_lam']:,})\n"
                f"🔘 [2] વિકલ્પ 2 પસંદ કરો: {opt2['raw']} ({sqft2} ચોરસ ફૂટ • ₹{quote2['total_lam']:,})\n"
                f"🔘 [3] ફ્રી લેસર માપણી વિઝિટ બુક કરો"
            )
        elif lang == "hi":
            opt1_block = (
                f"• *{opt1['raw']} ({sqft1} स्क्वायर फीट - सॉलिड सागवान)*:\n"
                f"  - नाप: {dim1_str_hi}\n"
                f"  - सॉलिड सागवान: {sqft1} sq.ft × ₹2400 = *₹{tot_t1:,} नेट* (लगभग ₹2400/स्क्वायर फीट)\n"
                f"  - *(अथवा लैमिनेट में: ₹{quote1['total_lam']:,} नेट)*"
            )
            opt2_block = (
                f"• *{opt2['raw']} ({sqft2} स्क्वायर फीट - सॉलिड सागवान)*:\n"
                f"  - नाप: {dim2_str_hi}\n"
                f"  - सॉलिड सागवान: {sqft2} sq.ft × ₹2400 = *₹{tot_t2:,} नेट* (लगभग ₹2400/स्क्वायर फीट)\n"
                f"  - *(अथवा लैमिनेट में: ₹{quote2['total_lam']:,} नेट)*"
            )
            opt_select = (
                f"👉 *आगे बढ़ने के लिए विकल्प चुनें:*\n"
                f"🔘 [1] विकल्प 1 चुनें: {opt1['raw']} ({sqft1} sq.ft • ₹{quote1['total_lam']:,})\n"
                f"🔘 [2] विकल्प 2 चुनें: {opt2['raw']} ({sqft2} sq.ft • ₹{quote2['total_lam']:,})\n"
                f"🔘 [3] फ्री लेज़र नाप विज़िट बुक करें"
            )
        else:
            opt1_block = (
                f"• *{opt1['raw']} ({sqft1} sq.ft. - Solid Teak)*:\n"
                f"  - Dimensions: {dim1_str_en}\n"
                f"  - Solid Teak: {sqft1} sq.ft × ₹2400 = *₹{tot_t1:,} net* (around ₹2400/sq.ft)\n"
                f"  - *(Or in Laminate: ₹{quote1['total_lam']:,} net)*"
            )
            opt2_block = (
                f"• *{opt2['raw']} ({sqft2} sq.ft. - Solid Teak)*:\n"
                f"  - Dimensions: {dim2_str_en}\n"
                f"  - Solid Teak: {sqft2} sq.ft × ₹2400 = *₹{tot_t2:,} net* (around ₹2400/sq.ft)\n"
                f"  - *(Or in Laminate: ₹{quote2['total_lam']:,} net)*"
            )
            opt_select = (
                f"👉 *Select your preferred option:*\n"
                f"🔘 [1] Choose Option 1: {opt1['raw']} ({sqft1} sq.ft • ₹{quote1['total_lam']:,})\n"
                f"🔘 [2] Choose Option 2: {opt2['raw']} ({sqft2} sq.ft • ₹{quote2['total_lam']:,})\n"
                f"🔘 [3] Book Free 15-Minute Laser Measurement Visit"
            )
    else:
        tot1_lam = quote1.get("total_lam") or quote1.get("total", 0)
        tot2_lam = quote2.get("total_lam") or quote2.get("total", 0)
        tot1_pu = quote1.get("total_pu") or int(round(tot1_lam * 1.27))
        tot2_pu = quote2.get("total_pu") or int(round(tot2_lam * 1.27))
        rate1_lam = quote1.get("rate_lam") or 1380
        rate2_lam = quote2.get("rate_lam") or 1380
        rate1_pu = quote1.get("rate_pu") or 1750
        rate2_pu = quote2.get("rate_pu") or 1750
        diff_val = abs(tot2_lam - tot1_lam)

        if lang == "gu":
            opt1_block = (
                f"• *વિકલ્પ 1: {opt1['raw']} ({sqft1} ચોરસ ફૂટ)*:\n"
                f"  - માપ: {dim1_str_gu}\n"
                f"  - 1mm એન્ટી-સ્ક્રેચ લેમિનેટ: {sqft1} ચોરસ ફૂટ × ₹{rate1_lam} = કુલ ખર્ચ આશરે *₹{tot1_lam:,}* થશે (આશરે ₹{rate1_lam}/ચોરસ ફૂટ)\n"
                f"  - પ્રીમિયમ 4-કોટ PU પોલિશ: {sqft1} ચોરસ ફૂટ × ₹{rate1_pu} = આશરે *₹{tot1_pu:,}* થશે (આશરે ₹{rate1_pu}/ચોરસ ફૂટ)"
            )
            opt2_block = (
                f"• *વિકલ્પ 2: {opt2['raw']} ({sqft2} ચોરસ ફૂટ)*:\n"
                f"  - માપ: {dim2_str_gu}\n"
                f"  - 1mm એન્ટી-સ્ક્રેચ લેમિનેટ: {sqft2} ચોરસ ફૂટ × ₹{rate2_lam} = કુલ ખર્ચ આશરે *₹{tot2_lam:,}* થશે (આશરે ₹{rate2_lam}/ચોરસ ફૂટ)\n"
                f"  - પ્રીમિયમ 4-કોટ PU પોલિશ: {sqft2} ચોરસ ફૂટ × ₹{rate2_pu} = આશરે *₹{tot2_pu:,}* થશે (આશરે ₹{rate2_pu}/ચોરસ ફૂટ)"
            )
            opt_select = (
                f"👉 *આગળ વધવા માટે વિકલ્પ પસંદ કરો:*\n"
                f"🔘 [1] વિકલ્પ 1 પસંદ કરો: {opt1['raw']} ({sqft1} ચોરસ ફૂટ • ₹{tot1_lam:,})\n"
                f"🔘 [2] વિકલ્પ 2 પસંદ કરો: {opt2['raw']} ({sqft2} ચોરસ ફૂટ • ₹{tot2_lam:,})\n"
                f"🔘 [3] ફ્રી લેસર માપણી વિઝિટ બુક કરો"
            )
        elif lang == "hi":
            opt1_block = (
                f"• *विकल्प 1: {opt1['raw']} ({sqft1} स्क्वायर फीट)*:\n"
                f"  - नाप: {dim1_str_hi}\n"
                f"  - 1mm एंटी-स्क्रैच लैमिनेट: {sqft1} sq.ft × ₹{rate1_lam} = कुल खर्च लगभग *₹{tot1_lam:,}* आएगा (लगभग ₹{rate1_lam}/स्क्वायर फीट)\n"
                f"  - प्रीमियम 4-कोट PU पॉलिश: {sqft1} sq.ft × ₹{rate1_pu} = लगभग *₹{tot1_pu:,}* बैठेगा (लगभग ₹{rate1_pu}/स्क्वायर फीट)"
            )
            opt2_block = (
                f"• *विकल्प 2: {opt2['raw']} ({sqft2} स्क्वायर फीट)*:\n"
                f"  - नाप: {dim2_str_hi}\n"
                f"  - 1mm एंटी-स्क्रैच लैमिनेट: {sqft2} sq.ft × ₹{rate2_lam} = कुल खर्च लगभग *₹{tot2_lam:,}* आएगा (लगभग ₹{rate2_lam}/स्क्वायर फीट)\n"
                f"  - प्रीमियम 4-कोट PU पॉलिश: {sqft2} sq.ft × ₹{rate2_pu} = लगभग *₹{tot2_pu:,}* बैठेगा (लगभग ₹{rate2_pu}/स्क्वायर फीट)"
            )
            opt_select = (
                f"👉 *आगे बढ़ने के लिए विकल्प चुनें:*\n"
                f"🔘 [1] विकल्प 1 चुनें: {opt1['raw']} ({sqft1} sq.ft • ₹{tot1_lam:,})\n"
                f"🔘 [2] विकल्प 2 चुनें: {opt2['raw']} ({sqft2} sq.ft • ₹{tot2_lam:,})\n"
                f"🔘 [3] फ्री लेज़र नाप विज़िट बुक करें"
            )
        else:
            opt1_block = (
                f"• *Option 1: {opt1['raw']} ({sqft1} sq.ft.)*:\n"
                f"  - Dimensions: {dim1_str_en}\n"
                f"  - In 1mm anti-scratch laminate: {sqft1} sq.ft × ₹{rate1_lam} = total cost comes to around *₹{tot1_lam:,}* net (around ₹{rate1_lam}/sq.ft)\n"
                f"  - In premium 4-coat PU polish: {sqft1} sq.ft × ₹{rate1_pu} = it comes to around *₹{tot1_pu:,}* net (around ₹{rate1_pu}/sq.ft)"
            )
            opt2_block = (
                f"• *Option 2: {opt2['raw']} ({sqft2} sq.ft.)*:\n"
                f"  - Dimensions: {dim2_str_en}\n"
                f"  - In 1mm anti-scratch laminate: {sqft2} sq.ft × ₹{rate2_lam} = total cost comes to around *₹{tot2_lam:,}* net (around ₹{rate2_lam}/sq.ft)\n"
                f"  - In premium 4-coat PU polish: {sqft2} sq.ft × ₹{rate2_pu} = it comes to around *₹{tot2_pu:,}* net (around ₹{rate2_pu}/sq.ft)"
            )
            opt_select = (
                f"👉 *Select your preferred option:*\n"
                f"🔘 [1] Choose Option 1: {opt1['raw']} ({sqft1} sq.ft • ₹{tot1_lam:,})\n"
                f"🔘 [2] Choose Option 2: {opt2['raw']} ({sqft2} sq.ft • ₹{tot2_lam:,})\n"
                f"🔘 [3] Book Free 15-Minute Laser Measurement Visit"
            )

    if lang == "gu":
        consult_text = (
            f"💡 *તમારા માટે કયું શ્રેષ્ઠ રહેશે?*\n"
            f"- *{smaller_opt['raw']} ({smaller_sqft} ચોરસ ફૂટ)*: બજેટ-ફ્રેન્ડલી છે (₹{diff_val:,} ની બચત) અને કોમ્પેક્ટ રૂમ, ગેસ્ટ રૂમ કે નાના ખૂણા માટે શ્રેષ્ઠ છે જેથી રૂમમાં મોકળાશ રહે.\n"
            f"- *{larger_opt['raw']} ({larger_sqft} ચોરસ ફૂટ)*: માસ્ટર બેડરૂમ માટે ફૂલ સ્ટોરેજ પૂરું પાડે છે જેમાં ડબલ હેંગિંગ, લોકર્સ, ડ્રોઅર્સ અને લોફ્ટ બધું સમાઈ જાય છે જેથી વધારાના કબાટની જરૂર ન પડે.\n"
            f"👉 *કારીગરની સલાહ*: જો દીવાલ પર જગ્યા અનુકૂળ હોય તો *{larger_opt['raw']}* લાંબા ગાળે સૌથી વધુ ઉપયોગી અને ફાયદાકારક સાબિત થશે!"
        )
        return (
            f"માપ મળી ગયું, {name_title}! બંને સાઇઝ (*{opt1['raw']}* અને *{opt2['raw']}*) નો સરખામણી સાથેનો ચોક્કસ અંદાજ: 🪵✨\n\n"
            f"18mm IS 710 વોટરપ્રૂફ મરીન પ્લાય અને હેટીચ જર્મન સોફ્ટ-ક્લોઝ ફિટિંગ્સ સાથે:\n\n"
            f"{opt1_block}\n\n"
            f"{opt2_block}\n\n"
            f"{consult_text}\n\n"
            f"આમાં 100% મટિરિયલ, ફિટિંગ્સ, વર્કશોપ મશીનિંગ, ટ્રાન્સપોર્ટ અને સાઇટ ઇન્સ્ટોલેશન સામેલ છે, કોઈ વધારાનો ખર્ચ નથી. વર્કશોપમાં {timeline} લાગે છે.\n\n"
            f"{opt_select}\n\n"
            f"{closing}"
        )
    elif lang == "hi":
        consult_text = (
            f"💡 *आपके लिए कौन सा बेहतर रहेगा?*\n"
            f"- *{smaller_opt['raw']} ({smaller_sqft} स्क्वायर फीट)*: बजट-अनुकूल है (₹{diff_val:,} की बचत) और छोटे बेडरूम/गेस्ट रूम के लिए बेहतरीन है ताकि चलने-फिरने की जगह खुली रहे।\n"
            f"- *{larger_opt['raw']} ({larger_sqft} स्क्वायर फीट)*: मास्टर बेडरूम के लिए फुल स्टोरेज प्रदान करता है जिसमें डबल हैंगिंग, लॉकर दराज और ऊपरी लॉफ्ट सब एक ही जगह समा जाता है।\n"
            f"👉 *कारीगर की सलाह*: यदि दीवार पर पर्याप्त जगह है तो *{larger_opt['raw']}* लंबे समय के लिए सबसे उपयोगी और वैल्यू-फॉर-मनी रहेगा!"
        )
        return (
            f"नाप समझ आ गया, {name_title}! दोनों साइज़ (*{opt1['raw']}* और *{opt2['raw']}*) का तुलनात्मक कोटेशन और विश्लेषण: 🪵✨\n\n"
            f"18mm IS 710 वाटरप्रूफ मरीन प्लाई और हेटिच जर्मन सॉफ्ट-क्लोज़ फिटिंग्स के साथ:\n\n"
            f"{opt1_block}\n\n"
            f"{opt2_block}\n\n"
            f"{consult_text}\n\n"
            f"इसमें पूरा रॉ मटेरियल, जर्मन हार्डवेयर, वर्कशॉप कारपेंट्री, डिलीवरी और ऑन-साइट फिटिंग सब शामिल है, अलग से कोई खर्च नहीं लगेगा। वर्कशॉप में {timeline} लगते हैं।\n\n"
            f"{opt_select}\n\n"
            f"{closing}"
        )
    else:
        consult_text = (
            f"💡 *Which is best for you?*\n"
            f"- *{smaller_opt['raw']} ({smaller_sqft} sq.ft.)*: Budget-friendly (saves around ₹{diff_val:,}) and compact. Ideal for a guest room, kids' room, or single wall run where preserving open walking clearance is essential.\n"
            f"- *{larger_opt['raw']} ({larger_sqft} sq.ft.)*: Complete full-capacity master bedroom storage with double hanging rods, lockable internal drawers, and luggage lofts so you never need separate cupboards or clutter.\n"
            f"👉 *Master Artisan Recommendation*: If your wall run comfortably allows it without blocking walkways or door swings, *{larger_opt['raw']}* gives far superior long-term utility and everyday value!"
        )
        return (
            f"Got your measurements, {name_title}! Here is a side-by-side comparison for both sizes (*{opt1['raw']}* vs *{opt2['raw']}*): 🪵✨\n\n"
            f"In 18mm IS 710 waterproof marine ply with Hettich German soft-close fittings:\n\n"
            f"{opt1_block}\n\n"
            f"{opt2_block}\n\n"
            f"{consult_text}\n\n"
            f"This is turn-key all-inclusive of raw materials, German hardware, workshop carpentry, transport, and complete site fitting with zero hidden charges. Workshop completion takes about {timeline}.\n\n"
            f"{opt_select}\n\n"
            f"{closing}"
        )


def generate_bargaining_response(session: CustomerSession, budget: Optional[int], user_text: str) -> str:
    """Generate master craftsman negotiation, value-engineering compromise, and counter-offer."""
    p_type = (session.project_type or "woodwork").lower()
    b_val = budget or session.customer_budget
    lang = getattr(session, "language", "en") or "en"

    # 1. Custom Bed Bargaining
    if "bed" in p_type or "palang" in p_type or "પલંગ" in p_type or "पलंग" in p_type:
        if b_val and b_val < 20000:
            if lang == "gu":
                return (
                    f"હું તમારા *₹{b_val:,}* ના બજેટને સંપૂર્ણ માન આપું છું, જી! 🙏\n\n"
                    f"કારીગર તરીકે હું સ્પષ્ટ કહું તો: IS 710 વોટરપ્રૂફ મરીન પ્લાય અને હેવી-ડ્યુટી હાઇડ્રોલિક પંપ સાથે કિંગ બેડ બનાવવા માટે માત્ર કાચો માલ જ ₹22,000+ નો આવે છે.\n\n"
                    f"પરંતુ આપણે મજબૂત અને ટકાઉ વિકલ્પ બનાવી શકીએ છીએ:\n\n"
                    f"• *મજબૂત ક્વીન પ્લેટફોર્મ બેડ*: સીઝન્ડ હાર્ડવુડ પ્લાયવુડ અને 1mm મેટ લેમિનેટ સાથે આશરે *₹22,000 – ₹25,000* માં બની જશે (જે માર્કેટના સસ્તા પાર્ટિકલ બોર્ડ કરતાં વર્ષો સુધી ટકશે).\n"
                    f"• *ડ્રોઅર સ્ટોરેજ*: મોંઘા હાઇડ્રોલિક પંપને બદલે નીચે સ્મૂધ પુલ-આઉટ ડ્રોઅર્સ રાખી શકીએ.\n"
                    f"• *કારીગર ઓફર*: જો તમે *₹22,000* સુધી કરી શકો, તો હું વ્યક્તિગત રીતે ઉત્તમ ક્વોલિટીનો બેડ બનાવી આપીશ!\n\n"
                    f"શું આપણે આ *₹22,000* ની ડિઝાઇન આગળ વધારીએ, કે પછી રૂબરૂ માપણી રાખીને સેમ્પલ્સ જોઈ લઈએ? 🪵✨"
                )
            elif lang == "hi":
                return (
                    f"मैं आपके *₹{b_val:,}* के बजट का पूरा सम्मान करता हूँ, जी! 🙏\n\n"
                    f"एक कारीगर के नाते सच्ची बात बताऊं तो: IS 710 वाटरप्रूफ मरीन प्लाई और हैवी हाइड्रोलिक पंप के साथ किंग बेड का केवल कच्चा माल और हार्डवेयर ही ₹22,000+ का आता है।\n\n"
                    f"लेकिन हम आपके बजट में बहुत बढ़िया विकल्प बना सकते हैं:\n\n"
                    f"• *मजबूत क्वीन प्लेटफॉर्म बेड*: सीजन्ड हार्डवुड प्लाई और 1mm मैट लैमिनेट में लगभग *₹22,000 – ₹25,000* में आजीवन चलने वाला बेड बन जाएगा।\n"
                    f"• *ड्रॉअर स्टोरेज*: महंगे हाइड्रोलिक पंप की जगह नीचे स्मूथ पुल-आउट ड्रॉअर्स दे सकते हैं।\n"
                    f"• *कारीगर काउंटर-ऑफर*: अगर आप *₹22,000* तक कर सकते हैं, तो मैं खुद आपके लिए बेहतरीन फिनिश में तैयार करवा दूंगा!\n\n"
                    f"क्या आप यह *₹22,000* का डिज़ाइन देखना चाहेंगे, या फिर घर पर नाप लेकर सैंपल्स दिखा दें? 🪵✨"
                )
            else:
                return (
                    f"I completely understand and respect your budget of *₹{b_val:,}*, Ji! 🙏\n\n"
                    f"Let me be completely transparent with you as a craftsman: A full King Size hydraulic bed in IS 710 waterproof marine ply with heavy-duty hydraulic pumps alone costs around ₹22,000+ in raw timber and hardware.\n\n"
                    f"However, we can definitely work together on smart value options:\n\n"
                    f"• *Sturdy Queen Platform Bed*: We can craft a sleek Queen platform bed in seasoned commercial hardwood ply with a 1mm matte laminate finish around *₹22,000 – ₹25,000* (giving you lifelong durability without failing like cheap market particle boards).\n"
                    f"• *Manual Drawer Storage*: We can use smooth bottom pull-out drawers instead of expensive hydraulic pump kits.\n"
                    f"• *Artisan Counter-Offer*: If you can stretch slightly to around *₹22,000*, I can personally craft a solid, lifelong Queen bed with drawer storage for you!\n\n"
                    f"Would you like to explore this *₹22,000* design, or shall we arrange a visit to discuss what best fits your space? 🪵✨"
                )
        elif b_val and b_val <= 35000:
            if lang == "gu":
                return (
                    f"તમારું *₹{b_val:,}* નું બજેટ જણાવવા બદલ આભાર! 🪵\n\n"
                    f"જ્યારે અમારો કિંગ હાઇડ્રોલિક બેડ ₹45k–₹70k નો છે, અમે તમારા બજેટમાં જ *₹26,000 – ₹32,000* માં પ્રીમિયમ હાર્ડવુડ પ્લાય સાથે ૨ ડ્રોઅર સ્ટોરેજ વાળો સુંદર *ક્વીન પ્લેટફોર્મ બેડ* બનાવી શકીએ છીએ!\n\n"
                    f"શું અમારી ટીમ લાકડા અને લેમિનેટના સેમ્પલ્સ લઈને તમને બતાવવા આવે? 📐"
                )
            elif lang == "hi":
                return (
                    f"अपना *₹{b_val:,}* का बजट साझा करने के लिए धन्यवाद! 🪵\n\n"
                    f"जहाँ हमारा किंग हाइड्रोलिक बेड ₹45k–₹70k का है, वहीं हम आपके बजट में *₹26,000 – ₹32,000* के अंदर प्रीमियम हार्डवुड प्लाई से २ बॉटम स्टोरेज ड्रॉअर्स वाला मजबूत *क्वीन प्लेटफॉर्म बेड* बना सकते हैं!\n\n"
                    f"क्या हमारी टीम लकड़ी और लैमिनेट के सैंपल्स लेकर आपके पास आए? 📐"
                )
            else:
                return (
                    f"Thank you for sharing your budget of *₹{b_val:,}*! 🪵\n\n"
                    f"While our King Size hydraulic bed with cushioned headboard is ₹45k–₹70k, we can handcraft a beautiful *Queen Platform Bed with 2 bottom storage drawers* in premium commercial hardwood ply for *₹26,000 – ₹32,000*, right in your range!\n\n"
                    f"Would you like our team to bring timber and laminate swatches to show you how sturdy this build is? 📐"
                )

    # 2. Sofa Bargaining
    if "sofa" in p_type or "couch" in p_type or "સોફા" in p_type or "सोफा" in p_type:
        if b_val and b_val < 20000:
            if lang == "gu":
                return (
                    f"હું તમારા *₹{b_val:,}* ના બજેટને માન આપું છું, જી! 🙏\n\n"
                    f"સોલિડ સાગવાન/શીશમ ફ્રેમ અને 40D હાઈ-ડેન્સિટી ફોમ સાથે ૩-સીટર સોફા માટે લાકડું, ફેબ્રિક અને કુશનનો ખર્ચ ₹18,000+ થાય છે.\n\n"
                    f"જો તમે *₹20,000 – ₹22,000* સુધી કરી શકો, તો અમે શીશમ વુડ ફ્રેમ અને પ્રીમિયમ કુશનિંગ સાથે મજબૂત સોફા તૈયાર કરી આપીશું!\n\n"
                    f"શું અમે સેમ્પલ્સ સાથે તમારી મુલાકાત ગોઠવીએ? 🪵✨"
                )
            elif lang == "hi":
                return (
                    f"मैं आपके *₹{b_val:,}* के बजट का आदर करता हूँ, जी! 🙏\n\n"
                    f"सॉलिड सागवान/शीशम लकड़ी और 40D हाई-डेंसिटी फोम वाले ३-सीटर सोफे के लिए लकड़ी, कुशन और फैब्रिक का खर्च ही ₹18,000+ आता है।\n\n"
                    f"अगर आप *₹20,000 – ₹22,000* तक खींच सकें, तो हम मजबूत शीशम वुड फ्रेम और वॉशेबल फैब्रिक में टिकाऊ सोफा तैयार कर देंगे!\n\n"
                    f"क्या हम कपड़े और लकड़ी के सैंपल लेकर आपके घर आएं? 🪵✨"
                )
            else:
                return (
                    f"I respect your budget of *₹{b_val:,}*, Ji! 🙏\n\n"
                    f"For a solid hardwood 3-seater sofa with 40D high-resilience foam, raw timber, cushions, and washable fabric alone cost ₹18,000+.\n\n"
                    f"If you can meet us around *₹20,000 – ₹22,000*, we can craft a sturdy solid Sheesham 3-seater with washable fabric covers for you!\n\n"
                    f"Shall we bring fabric and wood samples to your site? 🪵✨"
                )

    # 3. Modular Kitchen Bargaining
    if "kitchen" in p_type or "રસોઈ" in p_type or "रसोई" in p_type:
        if b_val and b_val < 100000:
            if lang == "gu":
                return (
                    f"હું તમારી વાત સમજી શકું છું, જી! *₹{b_val:,}* ના બજેટમાં આપણે સ્માર્ટ પ્લાનિંગ કરી શકીએ છીએ.\n\n"
                    f"મોડ્યુલર કિચનમાં સિંક નીચે બોઇલિંગ વોટરપ્રૂફ (IS 710) પ્લાય જરૂરી છે. ખર્ચ ઘટાડવા માટે:\n"
                    f"• *મિક્સ મટિરિયલ*: નીચેના ભીના ભાગમાં BWP મરીન પ્લાય અને ઉપરના સૂકા કબાટમાં કોમર્શિયલ પ્લાય વાપરીને કિંમત *₹90,000 – ₹1,10,000* સુધી લાવી શકીએ.\n"
                    f"• *ઓપન શેલ્વ્સ*: મોંઘા બોક્સને બદલે ફ્લોટિંગ શેલ્વ્સ.\n\n"
                    f"જો તમે *₹90,000 – ₹95,000* સુધી પહોંચી શકો, તો જર્મન સોફ્ટ-ક્લોઝ ફિટિંગ્સ સાથે ટકાઉ કિચન બની જશે! શું અમે સાઇટ પર આવીને લેઆઉટ પ્લાન બતાવીએ? 📐✨"
                )
            elif lang == "hi":
                return (
                    f"मैं समझता हूँ, जी! *₹{b_val:,}* के बजट में हम स्मार्ट तरीके से काम कर सकते हैं।\n\n"
                    f"किचन में सिंक के नीचे बॉइलिंग वाटरप्रूफ (IS 710) प्लाई जरूरी है। बजट में लाने के लिए:\n"
                    f"• *स्मार्ट मटेरियल मिक्स*: नीचे के हिस्से में BWP मरीन प्लाई और ऊपर सूखे कैबिनेट में कमर्शियल प्लाई का इस्तेमाल करके बजट *₹90,000 – ₹1,10,000* पर लाया जा सकता है।\n"
                    f"• *सॉफ्ट-क्लोज फिटिंग्स*: अगर आप *₹90,000 – ₹95,000* तक कर सकें, तो जर्मन फिटिंग्स के साथ वाटरप्रूफ किचन तैयार हो जाएगा!\n\n"
                    f"क्या हम साइट पर आकर लेआउट समझा दें? 📐✨"
                )
            else:
                return (
                    f"I hear you, Ji! Working within *₹{b_val:,}* is something we can help optimize smartly.\n\n"
                    f"For modular kitchens, using boiling water-proof (IS 710) ply is essential near sinks so wood never rots or swells. To bring the cost down closer to your budget:\n\n"
                    f"• *Value Material Mix*: We can use BWP marine ply for wet base units and durable commercial ply with 0.8mm laminate for dry overhead cabinets, bringing the cost down to *₹90,000 – ₹1,10,000*.\n"
                    f"• *Layout Optimization*: Mixing open floating shelves with core modular base cabinets.\n\n"
                    f"If you can meet us around *₹90,000 – ₹95,000*, we can deliver a dependable, moisture-proof kitchen with soft-close German fittings. Shall we visit your site to suggest a budget-optimized layout? 📐✨"
                )

    # 4. Custom Wardrobe Bargaining
    if "wardrobe" in p_type or "cupboard" in p_type or "closet" in p_type or "કબાટ" in p_type or "अलमारी" in p_type:
        if b_val and b_val < 60000:
            if lang == "gu":
                return (
                    f"તમારું *₹{b_val:,}* નું બજેટ જણાવવા બદલ આભાર! 🪵\n\n"
                    f"સ્લાઇડિંગ ડોર ટ્રેકનો ખર્ચ જ ₹15k–₹20k થઈ જાય છે. તમારા બજેટમાં:\n"
                    f"• *હિન્જ્ડ શટર્સ*: સાદા ખુલ્લા થતા દરવાજા જર્મન સોફ્ટ-ક્લોઝ હિન્જિસ સાથે ₹18,000 ની સીધી બચત કરાવશે.\n"
                    f"• *કુલ કિંમત*: આ રીતે વોર્ડરોબ *₹55,000 – ₹65,000* માં મજબૂત બની જશે.\n\n"
                    f"શું અમે દીવાલની સાઇઝ માપીને પક્કો હિસાબ કાઢી આપીએ? 🪚"
                )
            elif lang == "hi":
                return (
                    f"अपना *₹{b_val:,}* का बजट साझा करने के लिए धन्यवाद! 🪵\n\n"
                    f"स्लाइडिंग डोर ट्रैक का खर्च ही ₹15k–₹20k होता है। आपके बजट के अनुसार:\n"
                    f"• *हिन्ज्ड शटर्स*: सामान्य खुलने वाले दरवाज़े जर्मन सॉफ्ट-क्लोज़ कब्जों के साथ ₹18,000 तुरंत बचाते हैं।\n"
                    f"• *कुल लागत*: कुल खर्च *₹55,000 – ₹65,000* के अंदर आ जाएगा।\n\n"
                    f"क्या हम दीवार का नाप लेकर बिना लकड़ी की बर्बादी के पक्का कोटेशन दे दें? 🪚"
                )
            else:
                return (
                    f"I appreciate you sharing your budget of *₹{b_val:,}*! 🪵\n\n"
                    f"Sliding door track mechanisms alone cost ₹15k–₹20k. To give you the best durability for your budget:\n\n"
                    f"• *Hinged Shutters*: Classic hinged doors with soft-close German hinges save you ₹18,000 instantly.\n"
                    f"• *Smart Partitioning*: Streamlined internal drawers with commercial hardwood ply, bringing the total to *₹55,000 – ₹65,000*.\n\n"
                    f"Shall we measure your wall space during our free visit to calculate an exact quote with zero wood wastage? 🪚"
                )

    # 5. Dining Table Bargaining
    if "dining" in p_type or "table" in p_type or "ટેબલ" in p_type or "मेज" in p_type:
        if b_val and b_val < 25000:
            if lang == "gu":
                return (
                    f"હું તમારા *₹{b_val:,}* ના બજેટને સમજું છું! 🙏\n\n"
                    f"સીઝન્ડ સાગવાન કે શીશમ પેઢીઓ સુધી ટકે છે. *₹24,000 – ₹28,000* માં અમે સોલિડ શીશમ ૪-સીટર ટેબલ, અથવા ૬-સીટર ટેબલ સાથે એક બાજુ લાકડાની બેન્ચ બનાવી શકીએ છીએ (જે ૨ ખુરશીઓનો ખર્ચ બચાવે છે)!\n\n"
                    f"શું તમને *₹24,000* માં બેન્ચ કોમ્બિનેશન અનુકૂળ રહેશે? 🪵✨"
                )
            elif lang == "hi":
                return (
                    f"मैं आपके *₹{b_val:,}* के बजट को समझता हूँ! 🙏\n\n"
                    f"सीजन्ड सागवान या शीशम पीढ़ियों तक चलता है। लगभग *₹24,000 – ₹28,000* में हम सॉलिड शीशम ४-सीटर टेबल, या ६-सीटर टेबल के साथ एक तरफ वुडन बेंच बना सकते हैं (जिससे २ कुर्सियों का खर्च बचता है)!\n\n"
                    f"क्या आप *₹24,000* के आसपास बेंच कॉम्बिनेशन देखना चाहेंगे? 🪵✨"
                )
            else:
                return (
                    f"I understand your budget of *₹{b_val:,}*! 🙏\n\n"
                    f"Solid seasoned Teak or Sheesham is dense timber that lasts generations. For around *₹24,000 – ₹28,000*, we can craft a solid Sheesham 4-seater table, or a 6-seater table paired with a wooden dining bench on one side (which looks modern and saves the cost of 2 individual chairs)!\n\n"
                    f"Would you be open to a 4-seater or a bench combination around *₹24,000*? 🪵✨"
                )

    # 6. General Discount or Bargaining Request
    budget_mention = f" of *₹{b_val:,}*" if b_val else ""
    if lang == "gu":
        return (
            f"હું તમારા બજેટ{budget_mention} ને સંપૂર્ણ સમજું છું, જી! 🙏\n\n"
            f"વર્કશોપ-ડાયરેક્ટ કારીગર તરીકે અમારા ભાવ શોરૂમના કમિશન વગર પહેલેથી જ વાજબી ડાયરેક્ટ ડિસ્કાઉન્ટ (discount) દરો પર છે.\n\n"
            f"રૂબરૂ મુલાકાત વખતે અમે સૌજન્ય (courtesy) સાથે પ્લાયવુડ શીટની સાઇઝ અને કટીંગનું વેલ્યુ-એન્જિનિયરિંગ કરીને લાકડાનો બગાડ ઝીરો કરીશું, જેથી તમારી જરૂરિયાત મુજબનું શ્રેષ્ઠ ફર્નિચર તમારા બજેટની સૌથી નજીક લાવી શકાય! 🪵✨\n\n"
            f"શું આ *શનિવારે સવારે 11:30 વાગ્યે* અથવા *રવિવારે સાંજે 4:00 વાગ્યે* ફ્રી લેઝર માપણી મુલાકાત ગોઠવીએ? 📐"
        )
    elif lang == "hi":
        return (
            f"मैं आपके बजट{budget_mention} को पूरी तरह समझता हूँ, जी! 🙏\n\n"
            f"वर्कशॉप-डायरेक्ट होने के कारण हमारे दाम बिचौलियों और शोरूम कमीशन के बिना डायरेक्ट डिस्काउंट (discount) दरों पर आधारित हैं।\n\n"
            f"नाप विज़िट के दौरान हम सौजन्य (courtesy) से प्लाईवुड शीट कटिंग और लेआउट को इस तरह ऑप्टिमाइज़ करेंगे जिससे लकड़ी की बर्बादी न हो और काम आपके बजट के सबसे करीब आ सके! 🪵✨\n\n"
            f"क्या हम इस *शनिवार सुबह 11:30 बजे* या *रविवार शाम 4:00 बजे* 15 मिनट की फ्री विज़िट तय कर लें? 📐"
        )
    return (
        f"I completely understand your budget{budget_mention}, Ji! 🙏\n\n"
        f"As a workshop-direct atelier, our pricing already reflects direct discount rates with zero showroom markups or middleman commissions.\n\n"
        f"During our on-site measurement visit, we extend an artisan courtesy value-engineering review of the layout and sheet-cutting plan to eliminate raw material wastage, tailoring the build as closely as possible to your budget target! 🪵✨\n\n"
        f"Shall we book a quick 15-minute measurement visit this *Saturday at 11:30 AM* or *Sunday at 4:00 PM* to explore the best options for your space? 📐"
    )


@dataclass
class CustomerSession:
    """Multi-turn customer session context."""

    phone_number: str
    customer_name: Optional[str] = None
    language: str = "en"  # "en", "gu", "hi"
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    history: List[Dict[str, Any]] = field(default_factory=list)  # [{"role": "user"|"model", "text": "..."}]
    project_type: Optional[str] = None
    dimensions: Optional[str] = None
    preferred_materials: List[str] = field(default_factory=list)
    customer_budget: Optional[int] = None
    negotiation_stage: str = "none"  # "none", "bargaining", "compromise_offered", "accepted"
    appointment_status: str = "none"  # "none", "requested", "confirmed"
    appointment_slot: Optional[str] = None
    consultation_mode: str = "in_person"  # "in_person" or "virtual"
    notes: List[str] = field(default_factory=list)
    # Phase 1: State Machine & CRM integration
    lead_status: str = "NEW_ENQUIRY"
    locality: Optional[str] = None
    site_address: Optional[str] = None
    human_handover: bool = False
    opted_out: bool = False
    answered_fields: Set[str] = field(default_factory=set)
    just_confirmed_booking: bool = False
    comparison_options: List[Dict[str, Any]] = field(default_factory=list)
    unit_confirmed: bool = False
    dimension_unit: str = "ft"
    interpreted_height: Optional[float] = None
    interpreted_width: Optional[float] = None
    calculated_area_sqft: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        if isinstance(d.get("answered_fields"), set):
            d["answered_fields"] = list(d["answered_fields"])
        return d


class SessionStore:
    """Thread-safe multi-turn session repository."""

    def __init__(self, persist_db: bool = False) -> None:
        self._sessions: Dict[str, CustomerSession] = {}
        self._lock = threading.Lock()
        self.persist_db = persist_db

    def get_or_create(self, phone_number: str, customer_name: Optional[str] = None) -> CustomerSession:
        with self._lock:
            clean_phone = phone_number.strip().lstrip("+")
            invalid_names = {
                "others", "other", "customer", "client", "user", "admin", "contact",
                "unknown", "test", "demo", "none", "null", "false", "true", "undefined",
                "whatsapp", "someone", "person", "guest", "friend", "caller", "profile"
            }
            valid_name = customer_name.strip() if customer_name else None
            if valid_name and (valid_name.lower() in invalid_names or valid_name.lower().startswith("client")):
                valid_name = None

            if clean_phone not in self._sessions:
                # Hydrate from persistent SQLite CRM if enabled
                db_cust = None
                if self.persist_db:
                    try:
                        db_cust = crm.get_customer(clean_phone)
                    except Exception:
                        pass

                if db_cust:
                    stored_history = []
                    try:
                        stored_history = crm.get_conversation_history(clean_phone)
                    except Exception:
                        pass
                    sess = CustomerSession(
                        phone_number=clean_phone,
                        customer_name=valid_name or db_cust.get("name") or f"Client {clean_phone[-4:]}",
                        language=db_cust.get("language") or "en",
                        created_at=db_cust.get("created_at") or time.time(),
                        updated_at=db_cust.get("updated_at") or time.time(),
                        project_type=db_cust.get("project_type"),
                        dimensions=db_cust.get("dimensions"),
                        preferred_materials=db_cust.get("preferred_materials") or [],
                        customer_budget=db_cust.get("budget"),
                        consultation_mode=db_cust.get("consultation_mode") or "in_person",
                        lead_status=db_cust.get("lead_status") or "NEW_ENQUIRY",
                        locality=db_cust.get("locality"),
                        human_handover=bool(db_cust.get("human_handover", False)),
                        notes=[db_cust.get("notes")] if db_cust.get("notes") else [],
                        history=stored_history,
                    )
                else:
                    sess = CustomerSession(
                        phone_number=clean_phone,
                        customer_name=valid_name or f"Client {clean_phone[-4:]}",
                    )
                self._sessions[clean_phone] = sess

            session = self._sessions[clean_phone]
            if valid_name and session.customer_name != valid_name:
                session.customer_name = valid_name
            return session

    def get(self, phone_number: str) -> Optional[CustomerSession]:
        with self._lock:
            clean_phone = phone_number.strip().lstrip("+")
            return self._sessions.get(clean_phone)

    def get_all(self) -> List[Dict[str, Any]]:
        with self._lock:
            # Sort by last updated descending
            sorted_sessions = sorted(
                self._sessions.values(), key=lambda s: s.updated_at, reverse=True
            )
            return [s.to_dict() for s in sorted_sessions]

    def clear(self) -> None:
        with self._lock:
            self._sessions.clear()


ADDRESS_WORDS = [
    # Premises, buildings, and unit types
    "flat", "apartment", "apartments", "tower", "towers", "road", "street",
    "sector", "phase", "block", "society", "colony", "layout", "nagar", "nagor",
    "bungalow", "bunglow", "villa", "villas", "circle", "cross", "plaza", "wing",
    "complex", "arcade", "residency", "heights", "enclave", "building",
    "floor", "house", "makan", "ghar", "nivas", "niwas", "kunj", "kutir",
    "lane", "gali", "rasta", "marg", "pole", "pol", "khadki", "plot",
    "estate", "chawl", "avenue",
    # Landmarks
    "opposite", "near", "beside", "behind", "next to", "close to", "in front",
    # Prominent cities & areas (Gujarat and major metros)
    "ahmedabad", "amdavad", "surat", "vadodara", "baroda", "rajkot", "gandhinagar",
    "bhavnagar", "jamnagar", "junagadh", "anand", "nadiad", "morbi", "mehsana",
    "mumbai", "pune", "delhi", "bangalore", "bengaluru", "hyderabad", "chennai",
    "nehrunagar", "nehrunager", "satellite", "paldi", "bopal", "south bopal",
    "gota", "adajan", "vesu", "varachha", "vastrapur", "maninagar", "thaltej",
    "bodakdev", "navrangpura", "prahladnagar", "chandkheda", "ranip", "ghatlododia",
    "ghatlodia", "naranpura", "sabarmati", "motera", "memnagar", "ambawadi",
    "ellisbridge", "vejalpur", "jodhpur", "shilaj", "shela", "science city",
    "nikol", "naroda", "odhav", "narol", "vatva", "iscon", "sg highway",
    "s.g. highway", "c.g. road", "cg road", "ashram road", "sindhu bhavan",
    # Gujarati script
    "સોસાયટી", "નગર", "રોડ", "બંગલો", "ફ્લેટ", "સર્કલ", "પ્લાઝા", "વિંગ",
    "કોમ્પ્લેક્સ", "રેસિડેન્સી", "રેસીડેન્સી", "હાઈટ્સ", "બિલ્ડીંગ", "ઘર",
    "મકાન", "પાસે", "સામે", "પાછળ", "અમદાવાદ", "સુરત", "વડોદરા", "રાજકોટ",
    "ગાંધીનગર", "નહેરુનગર", "બોપલ", "સેટેલાઇટ", "ચાંદખેડા", "રાણીપ", "ગોટા",
    # Hindi script
    "सोसायटी", "नगर", "रोड", "बंगला", "फ्लैट", "सर्कल", "प्लाज़ा", "प्लाजा",
    "विंग", "कॉम्प्लेक्स", "रेसीडेंसी", "रेसिडेंसी", "हाइट्स", "बिल्डिंग",
    "घर", "मकान", "पास", "सामने", "पीछे", "अहमदाबाद", "सूरत", "वडोदरा",
    "राजकोट", "गांधीनगर", "नेहरूनगर", "बोपल", "सैटेलाइट"
]
ADDRESS_SHORT_WORDS = {"rd", "st", "nr", "opp", "flr", "apt", "bldg"}

MATERIALS_MAP = {
    "teak": "First-Grade Teak (Sagwan)",
    "sagwan": "First-Grade Teak (Sagwan)",
    "sagvan": "First-Grade Teak (Sagwan)",
    "saagwan": "First-Grade Teak (Sagwan)",
    "sag": "First-Grade Teak (Sagwan)",
    "સાગવાન": "First-Grade Teak (Sagwan)",
    "સાગ": "First-Grade Teak (Sagwan)",
    "સાંગવાન": "First-Grade Teak (Sagwan)",
    "सागवान": "First-Grade Teak (Sagwan)",
    "साग": "First-Grade Teak (Sagwan)",
    "sheesham": "Solid Indian Rosewood (Sheesham)",
    "shisham": "Solid Indian Rosewood (Sheesham)",
    "shesham": "Solid Indian Rosewood (Sheesham)",
    "sisham": "Solid Indian Rosewood (Sheesham)",
    "rosewood": "Solid Indian Rosewood (Sheesham)",
    "સીસમ": "Solid Indian Rosewood (Sheesham)",
    "શીશમ": "Solid Indian Rosewood (Sheesham)",
    "शीशम": "Solid Indian Rosewood (Sheesham)",
    "सीसम": "Solid Indian Rosewood (Sheesham)",
    "ply": "IS 710 Marine Plywood (BWP)",
    "plywood": "IS 710 Marine Plywood (BWP)",
    "plai": "IS 710 Marine Plywood (BWP)",
    "marine ply": "IS 710 Marine Plywood (BWP)",
    "bwp": "IS 710 Marine Plywood (BWP)",
    "પ્લાય": "IS 710 Marine Plywood (BWP)",
    "પ્લાયવુડ": "IS 710 Marine Plywood (BWP)",
    "प्लाई": "IS 710 Marine Plywood (BWP)",
    "प्लाईवुड": "IS 710 Marine Plywood (BWP)",
    "laminate": "1mm Anti-Scratch Laminate",
    "sunmica": "1mm Anti-Scratch Laminate",
    "sun mica": "1mm Anti-Scratch Laminate",
    "mica": "1mm Anti-Scratch Laminate",
    "lemnet": "1mm Anti-Scratch Laminate",
    "લેમિનેટ": "1mm Anti-Scratch Laminate",
    "સનમાઇકા": "1mm Anti-Scratch Laminate",
    "लैमिनेट": "1mm Anti-Scratch Laminate",
    "सनमाइका": "1mm Anti-Scratch Laminate",
    "veneer": "Natural Wood Veneer",
    "vinier": "Natural Wood Veneer",
    "વિનિયર": "Natural Wood Veneer",
    "विनीयर": "Natural Wood Veneer",
    "pu": "Polyurethane (PU) Polish",
    "pu polish": "Polyurethane (PU) Polish",
    "deco": "Polyurethane (PU) Polish",
    "duco": "Polyurethane (PU) Polish",
    "પોલિશ": "Polyurethane (PU) Polish",
    "પીયુ": "Polyurethane (PU) Polish",
    "पॉलिश": "Polyurethane (PU) Polish",
    "पीयू": "Polyurethane (PU) Polish",
    "acrylic": "High-Gloss Acrylic Finish",
    "acrilic": "High-Gloss Acrylic Finish",
    "એક્રેલિક": "High-Gloss Acrylic Finish",
    "एक्रेलिक": "High-Gloss Acrylic Finish",
    "ash": "Solid White Ash",
    "oak": "White Oak",
}

NO_TIME_KEYWORDS = [
    "no time", "don't have time", "dont have time", "not have time", "busy",
    "cannot visit", "cant visit", "can't visit", "cannot meet", "cant meet", "can't meet",
    "not free", "not available", "online only", "in chat", "on chat", "over chat", "online estimate",
    "confirm in chat", "chat confirmation", "send photos", "send pics", "share photos", "share pics", "chat mein batao",
    "chat ma kaho", "time nathi", "samay nahi", "time nahi",
    "સમય નથી", "ટાઇમ નથી", "વ્યસ્ત છું", "ચેટમાં કહો", "ચેટ પર", "ચેટમાં જણાવો", "સમય નથી મળતો",
    "समय नहीं है", "टाइम नहीं है", "व्यस्त हूँ", "विज़िट नहीं हो पाएगी", "चैट पर बताओ", "चैट में बताओ", "ऑनलाइन बताओ"
]

def has_address_marker(text: str) -> bool:
    text_lower = text.lower()
    words = set(re.findall(r"\b\w+\b", text_lower))
    if any(marker in text_lower for marker in ADDRESS_WORDS):
        return True
    if bool(words.intersection(ADDRESS_SHORT_WORDS)) or "b/h" in text_lower:
        return True
    return False


def is_cannot_send_photo(text: str) -> bool:
    """Detect if customer expresses inability to upload, send, or show photos."""
    text_lower = text.lower()
    phrases = [
        "cannot send pic", "cant send pic", "can't send pic", "cannot send photo", "cant send photo", "can't send photo",
        "cannot upload", "cant upload", "can't upload", "unable to upload", "not able to upload",
        "cannot show", "cant show", "can't show", "unable to show", "not able to show",
        "cannot share", "cant share", "can't share", "unable to share", "not able to share",
        "cannot attach", "cant attach", "can't attach", "unable to attach",
        "cannot provide", "cant provide", "not able to provide",
        "cannot send", "cant send", "can't send", "unable to send", "not able to send",
        "pic cannot", "pics cannot", "photo cannot", "photos cannot", "picture cannot", "pictures cannot",
        "pic cant", "pics cant", "photo cant", "photos cant",
        "pic can't", "pics can't", "photo can't", "photos can't",
        "pic unable", "photo unable", "not properly", "failed to upload", "upload failed",
        "problem uploading", "problem in upload", "upload issue", "error uploading",
        "photo upload nahi", "pic upload nahi", "photo send nahi", "pic send nahi",
        "photo nahi bhej", "pic nahi bhej", "photo nahi bhej sakta", "photo nahi bhej sakti", "photo nahi bhej sakte",
        "photo upload nahi ho raha", "photo send nahi ho raha", "pic nahi ja rahi",
        "photo nahi aa rahi", "photo bhej nahi sakta", "upload nahi ho raha",
        "photo nathi mokli shakto", "photo nathi mokli shakat", "photo mokli nathi shakto",
        "upload nathi thato", "upload nathi thatu", "photo nathi", "pic nathi",
        "photo nathi aavti", "photo share nathi kari shakto",
        "ફોટો અપલોડ નથી", "ફોટા અપલોડ નથી", "અપલોડ નથી થતો", "અપલોડ નથી થતી", "અપલોડ નથી થતું", "ફોટો નથી મોકલી", "નથી મોકલી શકતો",
        "फोटो अपलोड नहीं", "अपलोड नहीं हो रहा", "अपलोड नहीं हो रही", "फोटो नहीं भेज सकता", "नहीं भेज सकता"
    ]
    if any(p in text_lower for p in phrases):
        return True

    has_photo_kw = any(k in text_lower for k in [
        "pic", "pics", "photo", "photos", "picture", "pictures", "image", "images",
        "ફોટો", "ફોટા", "તસવીર", "તસ્વીર",
        "फोटो", "तस्वीर", "पिक", "पिक्चर"
    ])
    has_neg_kw = any(k in text_lower for k in [
        "cannot", "cant", "can't", "unable", "not able", "failed", "problem", "error", "issue", "not",
        "nahi", "nathi",
        "નથી", "નહિ", "નહીં", "ના",
        "नहीं", "ना", "मुश्किल", "दिक्कत", "समस्या"
    ])
    has_action_kw = any(k in text_lower for k in [
        "send", "upload", "share", "show", "attach", "bhej", "mokl", "ચડાવી", "આપ",
        "અપલોડ", "મોકલ", "મોકલી", "શેર", "બતાવ",
        "अपलोड", "भेज", "भेजना", "शेयर", "दिखा"
    ])
    if has_photo_kw and has_neg_kw and has_action_kw:
        return True

    return False


def parse_custom_slot_time(text: str, lang: str = "en") -> Optional[str]:
    """Parse custom appointment day and time from customer message (e.g., 'sunday 1:00 PM', 'tomorrow 3 pm', 'kal 3 baje')."""
    text_lower = text.lower()
    
    # 1. Extract specific time if present
    extracted_time = None
    
    # Pattern A: HH:MM with optional am/pm or Indic o'clock
    colon_m = re.search(r"\b([01]?\d:[0-5]\d)\s*(am|pm|a\.m\.|p\.m\.|વાગ્યે|વાગે|બજે|बजे|baje|vagye|vage)?\b", text_lower)
    if colon_m:
        raw_t = colon_m.group(1)
        period = colon_m.group(2) or ""
        period_str = ""
        if "am" in period or "a.m." in period:
            period_str = "AM"
        elif "pm" in period or "p.m." in period:
            period_str = "PM"
        else:
            h = int(raw_t.split(":")[0])
            if any(w in text_lower for w in ["morning", "સવારે", "सुबह", "savare", "subah"]):
                period_str = "AM"
            elif any(w in text_lower for w in ["afternoon", "evening", "night", "સાંજે", "બપોરે", "दोपहर", "शाम", "saanje", "bapore", "shaam", "dopahar"]) or (1 <= h <= 6):
                period_str = "PM"
            elif 7 <= h <= 11:
                period_str = "AM"
            elif h == 12:
                period_str = "PM"
        extracted_time = f"{raw_t} {period_str}".strip()

    # Pattern B: 1pm, 2 pm, 10 am, 3 baje, 4 vagye (single hour + am/pm or Indic o'clock)
    if not extracted_time:
        hour_m = re.search(r"\b([01]?\d)\s*(am|pm|a\.m\.|p\.m\.|વાગ્યે|વાગે|બજે|बजे|baje|vagye|vage)\b", text_lower)
        if hour_m:
            raw_h = hour_m.group(1)
            period = hour_m.group(2)
            if "am" in period:
                extracted_time = f"{raw_h}:00 AM"
            elif "pm" in period:
                extracted_time = f"{raw_h}:00 PM"
            else:
                h_val = int(raw_h)
                period_str = "AM" if any(w in text_lower for w in ["morning", "સવારે", "सुबह", "savare", "subah"]) or (7 <= h_val <= 11) else "PM"
                extracted_time = f"{raw_h}:00 {period_str}"

    # 2. Extract day
    day = None
    if any(w in text_lower for w in ["sunday", "sun", "રવિવાર", "રવિવારે", "रविवार", "ravivar", "raviwar", "ravivare", "raviware"]):
        day = "Sunday"
    elif any(w in text_lower for w in ["saturday", "sat", "શનિવાર", "શનિવારે", "शनिवार", "shanivar", "shaniwar", "shanivare", "shaniware", "weekend"]):
        day = "Saturday"
    elif any(w in text_lower for w in ["tomorrow", "કાલે", "કાલ", "कल", "kal", "kale"]):
        day = "Tomorrow"
    elif any(w in text_lower for w in ["today", "આજે", "आज", "aaj", "aaje"]):
        day = "Today"
    elif any(w in text_lower for w in ["monday", "mon", "સોમવાર", "સોમવારે", "सोमवार", "somvar", "somwar"]):
        day = "Monday"
    elif any(w in text_lower for w in ["tuesday", "tue", "મંગળવાર", "મંગળવારે", "मंगलवार", "mangalvar", "mangalwar"]):
        day = "Tuesday"
    elif any(w in text_lower for w in ["wednesday", "wed", "બુધવાર", "બુધવારે", "बुधवार", "budhvar", "budhwar"]):
        day = "Wednesday"
    elif any(w in text_lower for w in ["thursday", "thu", "ગુરુવાર", "ગુરુવારે", "गुरुवार", "guruvar", "guruwar"]):
        day = "Thursday"
    elif any(w in text_lower for w in ["friday", "fri", "શુક્રવાર", "શુક્રવારે", "शुक्रवार", "shukravar", "shukrawar"]):
        day = "Friday"
    
    # 3. Combine day and time appropriately
    if day == "Sunday":
        if extracted_time:
            if lang == "gu":
                return f"રવિવારે {extracted_time} વાગ્યે (Sunday {extracted_time})"
            elif lang == "hi":
                return f"रविवार {extracted_time} बजे (Sunday {extracted_time})"
            return f"Sunday at {extracted_time}"
        else:
            if lang == "gu":
                return "રવિવારે સાંજે 4:00 વાગ્યે (Sunday 4:00 PM)"
            elif lang == "hi":
                return "रविवार शाम 4:00 बजे (Sunday 4:00 PM)"
            return "Sunday at 4:00 PM"
    elif day == "Saturday":
        if extracted_time:
            if lang == "gu":
                return f"શનિવારે {extracted_time} વાગ્યે (Saturday {extracted_time})"
            elif lang == "hi":
                return f"शनिवार {extracted_time} बजे (Saturday {extracted_time})"
            return f"Saturday at {extracted_time}"
        else:
            if lang == "gu":
                return "શનિવારે સવારે 11:30 વાગ્યે (Saturday 11:30 AM)"
            elif lang == "hi":
                return "शनिवार सुबह 11:30 बजे (Saturday 11:30 AM)"
            return "Saturday at 11:30 AM"
    elif day == "Tomorrow":
        if extracted_time:
            if lang == "gu":
                return f"કાલે {extracted_time} વાગ્યે (Tomorrow {extracted_time})"
            elif lang == "hi":
                return f"कल {extracted_time} बजे (Tomorrow {extracted_time})"
            return f"Tomorrow at {extracted_time}"
        else:
            if lang == "gu":
                return "કાલે (Tomorrow)"
            elif lang == "hi":
                return "कल (Tomorrow)"
            return "Tomorrow"
    elif day:
        if extracted_time:
            return f"{day} at {extracted_time}"
        return day
    elif extracted_time:
        return f"at {extracted_time}"

    return None


class CarpenterAgent:
    """Carpenter AI Agent Brain with Google Gemini integration and domain fallback."""

    def __init__(self, session_store: Optional[SessionStore] = None) -> None:
        self.sessions = session_store or SessionStore()
        self.gemini_configured: bool = config.is_gemini_configured
        self._api_key: str = config.GEMINI_API_KEY
        self._model: str = config.GEMINI_MODEL or "gemini-3.5-flash-lite"
        self._client: Any = None
        self._init_gemini_client()

    def _init_gemini_client(self) -> None:
        """Initialize Google GenAI client if credentials are configured."""
        if self.gemini_configured and self._api_key:
            logger.info(f"Initialized Google Gemini integration with model: {self._model}")
        else:
            logger.info("GEMINI_API_KEY not configured. Running with domain-specific Master Carpenter engine.")

    def _build_system_instruction(self, session: CustomerSession, user_text: str = "") -> str:
        """Build contextual master carpenter system prompt with live session context."""
        ctx = [MASTER_CARPENTER_SYSTEM_PROMPT]

        # 0. Strict Language Directive matching the customer's input
        lang = detect_language(user_text) if user_text else getattr(session, "language", "en")
        if not lang or lang == "en":
            if any("\u0a80" <= ch <= "\u0aff" for ch in user_text):
                lang = "gu"
            elif any("\u0900" <= ch <= "\u097f" for ch in user_text):
                lang = "hi"
            else:
                lang = "en"

        ctx.insert(0, (
            "CRITICAL WHATSAPP BREVITY REQUIREMENT:\n"
            "- You are chatting on WhatsApp. Keep your responses SHORT, CONCISE, and under 80–120 words total!\n"
            "- NEVER write long essays, multi-paragraph explanations, or repetitive headers.\n"
            "- 1 short friendly sentence, 3-5 concise bullets, and 1 direct question/call-to-action."
        ))

        if lang == "gu":
            ctx.insert(1, "CRITICAL LANGUAGE DIRECTIVE: The customer's latest message is in GUJARATI (ગુજરાતી). Reply completely and naturally in authentic GUJARATI with Gujarati script (under 90 words), addressing them warmly as 'ભાઈ / બહેન / જી'.")
        elif lang == "hi":
            ctx.insert(1, "CRITICAL LANGUAGE DIRECTIVE: The customer's latest message is in HINDI / HINGLISH. Reply in polite, respectful HINDI (Devanagari script or Hinglish matching their tone, under 90 words), addressing them warmly as 'जी'.")
        else:
            ctx.insert(1, "CRITICAL LANGUAGE DIRECTIVE: Even if previous conversation turns were in another language, the customer's LATEST message is in ENGLISH. Reply completely and exclusively in polite, professional, natural ENGLISH (under 90 words). Do NOT use Hindi or Gujarati words or script.")

        ctx.append("\nCURRENT LIVE CUSTOMER & WORKSHOP CONTEXT:")
        if session.customer_name:
            ctx.append(f"- Customer Name: {session.customer_name} (address them respectfully as '{session.customer_name} ji / ભાઈ / બહેન')")
        if session.locality:
            ctx.append(f"- Customer Locality: {session.locality}, Ahmedabad")
        if session.project_type:
            ctx.append(f"- Identified Furniture / Project: {session.project_type}")
        if session.dimensions:
            ctx.append(f"- Identified Dimensions / Space: {session.dimensions}")
        if getattr(session, "interpreted_height", None) and getattr(session, "interpreted_width", None):
            u_status = "Confirmed" if getattr(session, "unit_confirmed", False) else "Unconfirmed (Ask user to confirm feet, inches, or mm)"
            ctx.append(f"- Interpreted Dimensions: Height = {session.interpreted_height} {session.dimension_unit}, Width = {session.interpreted_width} {session.dimension_unit} ({u_status})")
            if getattr(session, "calculated_area_sqft", None):
                ctx.append(f"- Calculated Area: {session.interpreted_height} {session.dimension_unit} × {session.interpreted_width} {session.dimension_unit} = {session.calculated_area_sqft} sq. ft.")
        if session.preferred_materials:
            ctx.append(f"- Preferred Materials: {', '.join(session.preferred_materials)}")
        if session.appointment_status in ("requested", "confirmed"):
            ctx.append(f"- Site Visit Booking Status: {session.appointment_status.upper()} for slot: {session.appointment_slot or 'Upcoming'}")
        if session.site_address:
            ctx.append(f"- Site Address: {session.site_address}")

        ctx.append(
            "\nCRITICAL RULES FOR INITIAL / UNDERSPECIFIED CUSTOMER INQUIRIES:\n"
            "- When a customer sends a simple or underspecified message such as 'I want to make 3 windows' or 'I need a wardrobe':\n"
            "  1. Warmly acknowledge the requirement first.\n"
            "  2. Ask relevant clarifying questions ONE STEP AT A TIME to understand the project.\n"
            "  3. NEVER assume material, design, dimensions, price, delivery time, or appointment availability.\n"
            "  4. Ask only for missing information (e.g. approximate dimensions/wall openings and preferred wood/material), one step at a time.\n"
            "  5. Do NOT calculate quotations or push appointment booking until verified measurements and materials are provided.\n"
        )

        ctx.append(
            "\nWORKSHOP TURNKEY SPECIFICATIONS & PRICING RULES:\n"
            "- Carcass Plywood: Calibrated 18mm IS 710 boiling-water-proof (BWP) marine ply\n"
            "- Hardware: Hettich German soft-close hinges and telescopic channels\n"
            "- 1mm Anti-scratch Laminate Turnkey Rate: ~₹1,380 per sq.ft\n"
            "- Premium 4-Coat Italian PU Polish Turnkey Rate: ~₹1,750 per sq.ft\n"
            "- Solid CP Teak (Sagwan): ~₹2,400 per sq.ft\n"
            "- Modular Kitchen Turnkey Rate (IS 710 + SS 304 baskets + Hettich tandem boxes): ~₹1,850 per sq.ft\n"
            "- Solid Wood Dining Table: 6-seater ₹38,000–₹55,000, 8-seater ₹55,000–₹78,000 in solid Teak/Sheesham\n"
            "- Wooden Sofa Set: 3-seater ₹22,000–₹35,000 with 40D high-resilience cushions\n"
        )

        ctx.append(
            "\nCRITICAL RULES FOR MULTI-DIMENSION COMPARISONS & OPTIONS SELECTION (e.g. 6x4 or 10x10):\n"
            "- Keep response concise and crisp under 90-110 words total.\n"
            "- Briefly show both sizes side-by-side (standard 2 ft depth):\n"
            "  • *Option 1 (6x4 ft = 24 sq.ft.)*: Laminate ₹33,120 net | PU ₹42,000 net\n"
            "  • *Option 2 (10x10 ft = 100 sq.ft.)*: Laminate ₹1,38,000 net | PU ₹1,75,000 net\n"
            "- 1-sentence recommendation on which is best: 6x4 is compact & budget-friendly for small rooms/niches; 10x10 provides maximum floor-to-ceiling storage for master bedrooms.\n"
            "- Selectable options:\n"
            "  🔘 [1] Choose 6×4 ft (₹33,120)\n"
            "  🔘 [2] Choose 10×10 ft (₹1,38,000)\n"
            "  🔘 [3] Book Free Laser Measurement Visit\n"
            "- When customer selects [1] or [2] or types 1 or 2, acknowledge the choice in 2 short lines and invite them for a free measurement visit on Saturday 11:30 AM or Sunday 4:00 PM.\n"
        )
        return "\n".join(ctx)

    def _build_gemini_contents(self, history: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Format multi-turn conversation history for Gemini API alternating user and model turns."""
        cleaned_contents: List[Dict[str, Any]] = []
        for turn in history[-10:]:
            role = turn.get("role")
            text = (turn.get("text") or "").strip()
            if not text or role not in ("user", "model"):
                continue
            if not cleaned_contents:
                if role != "user":
                    continue  # Gemini contents must start with user
                cleaned_contents.append({"role": "user", "parts": [{"text": text}]})
            else:
                if cleaned_contents[-1]["role"] == role:
                    cleaned_contents[-1]["parts"][0]["text"] += f"\n{text}"
                else:
                    cleaned_contents.append({"role": role, "parts": [{"text": text}]})
        return cleaned_contents

    def _generate_gemini_response(self, session: CustomerSession, user_text: str) -> Optional[str]:
        """Directly call Google Gemini API with system prompt and live conversation history."""
        if not getattr(self, "gemini_configured", False) or not getattr(self, "_api_key", None):
            return None

        system_instruction = self._build_system_instruction(session, user_text)
        contents = self._build_gemini_contents(session.history)
        if not contents:
            contents = [{"role": "user", "parts": [{"text": user_text}]}]

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self._model}:generateContent?key={self._api_key}"
        payload = {
            "system_instruction": {"parts": [{"text": system_instruction}]},
            "contents": contents,
            "generationConfig": {
                "temperature": 0.5,
                "maxOutputTokens": 320,
            },
        }

        try:
            resp = requests.post(url, json=payload, timeout=12)
            if resp.status_code == 200:
                data = resp.json()
                candidates = data.get("candidates", [])
                if candidates:
                    parts = candidates[0].get("content", {}).get("parts", [])
                    if parts:
                        text = parts[0].get("text", "").strip()
                        if text:
                            return text
            logger.warning(f"Gemini API returned status {resp.status_code}: {resp.text[:200]}")
        except Exception as err:
            logger.warning(f"Gemini API call failed: {err}")
        return None

    def _extract_project_metadata(self, session: CustomerSession, user_text: str) -> None:
        """Extract project specifications and scheduling intent from conversation text."""
        text_lower = user_text.lower()
        clean_tokens = set(re.sub(r"[^\w\s\u0900-\u097F\u0A80-\u0AFF]", " ", text_lower).split())
        words = set(re.findall(r"\b\w+\b", text_lower)).union(clean_tokens)

        # Extract Ahmedabad locality if present
        loc = detect_ahmedabad_locality(user_text)
        if loc:
            session.locality = loc

        # Detect and persist language
        detected_lang = detect_language(user_text)
        english_intent_words = {
            "i", "want", "to", "make", "need", "looking", "for", "please", "price",
            "how", "much", "cost", "can", "you", "build", "create", "what", "is"
        }
        if detected_lang in ("gu", "hi"):
            session.language = detected_lang
        elif len(words.intersection(english_intent_words)) >= 2:
            if not any("\u0a80" <= ch <= "\u0aff" or "\u0900" <= ch <= "\u097f" for ch in user_text):
                session.language = "en"
        elif not getattr(session, "language", None):
            session.language = detected_lang or "en"

        # Project type detection (Multilingual: Gujarati, Hindi, English, and common typos)
        matched_items: List[str] = []

        # 0. Full Home Furniture / Whole Flat / Complete Interior Woodwork
        if any(w in text_lower for w in [
            "full home", "full house", "whole home", "whole house", "complete home", "all furniture",
            "home furniture", "flat furniture", "apartment furniture", "bungalow furniture", "villa furniture",
            "full flat", "whole flat", "3bhk", "2bhk", "4bhk", "1bhk", "full woodwork", "complete woodwork",
            "interior", "interiors", "interior woodwork",
            "આખા ઘરનું", "આખા ઘર", "ઘરનું બધું", "બધું ફર્નિચર", "નવું ઘર", "નવા ઘર",
            "पूरे घर", "पूरा घर", "घर का पूरा", "सारा फर्नीचर", "नया घर", "नए घर", "फुल होम"
        ]):
            matched_items.append("Full Home Woodwork")

        # 1. Wardrobe / Cupboard / Almirah
        if any(w in text_lower for w in [
            "wardrobe", "wardrobes", "wardrob", "wardroob", "vadrob", "wadrobe", "ward robe",
            "cupboard", "cupbord", "cubboard", "closet", "almirah", "almari", "kabaat", "kapat",
            "કબાટ", "अलमारी", "अलमीरा"
        ]):
            matched_items.append("Custom Wardrobe")

        # 2. Cabinet / Credenza / Sideboard
        if any(w in text_lower for w in [
            "cabinet", "cabinets", "cabinate", "cabinates", "cabinat", "cabenet", "cabenat", "kabinet",
            "sideboard", "credenza", "crockery unit", "crockery cabinet", "crockery",
            "storage cabinet", "કેબિનેટ", "कैबिनेट"
        ]) and "Custom Wardrobe" not in matched_items:
            matched_items.append("Custom Storage Cabinet")

        # 3. Modular Kitchen
        if any(w in text_lower for w in [
            "kitchen", "kitchens", "kichen", "kitcen", "kicthan", "modular kitchen",
            "rasoi", "રસોઈ", "રંસોઈ", "રંસોઇ", "રંગોઈ", "रसोई", "किचन"
        ]):
            matched_items.append("Modular Kitchen")

        # 4. Windows
        if any(w in text_lower for w in [
            "window", "windows", "khidki", "khidkhi", "khidaki", "khidkiya", "khidkiyan",
            "bari", "બારી", "બારીઓ", "बारी", "खिड़की", "खिड़कियां", "खिडकी", "खिडकिया"
        ]):
            matched_items.append("Custom Wooden Windows")

        # 5. Dining Table vs Custom Wooden Chairs
        has_chair_kw = any(w in text_lower for w in [
            "chair", "chairs", "khurshi", "khursi", "kursi", "kursiya", "kursiyan",
            "armchair", "rocking chair", "wooden chair", "wooden chairs", "dining chair", "dining chairs",
            "ખુરશી", "ખુરશીઓ", "લાકડાની ખુરશી", "કુર્સી", "कुर्सी", "कुर्सियां", "कुर्सियाँ", "लकड़ी की कुर्सी"
        ])
        has_table_kw = any(w in text_lower for w in [
            "dining table", "dinning table", "dinner table", "table", "mej",
            "ડાઇનિંગ ટેબલ", "ડાઇનિંગ", "डाइनिंग टेबल", "डाइनिंग", "मेज"
        ]) and not any(k in text_lower for k in ["study table", "dressing table", "coffee table", "office table"])

        if has_table_kw:
            matched_items.append("Solid Wood Dining Table")
        elif has_chair_kw:
            matched_items.append("Custom Wooden Chairs")

        # 6. Wooden Sofa
        if any(w in text_lower for w in [
            "sofa", "sofas", "soffa", "couch", "setee", "diwan",
            "સોફા", "સોફો", "सोफा", "बैठक", "दीवान"
        ]):
            matched_items.append("Custom Wooden Sofa")

        # 7. Bed
        if any(w in words for w in ["bed", "beds", "palang", "khat", "khatiya", "પલંગ", "ખાટલો", "पलंग", "खाट"]) or any(
            k in text_lower for k in ["storage bed", "hydraulic bed", "king bed", "queen bed", "bed with storage", "box bed"]
        ):
            matched_items.append("Custom Storage Bed")

        # 8. Wooden Door & Frame
        if any(w in text_lower for w in [
            "door", "doors", "entrance door", "chaukhat", "carving door", "darwaza", "darwaja", "darwajo",
            "દરવાજો", "દરવાજા", "ચોખટ", "દરવાજાઓ", "दरवाज़ा", "दरवाजा", "चौखट", "दरवाजे"
        ]):
            matched_items.append("Wooden Door & Frame")

        # 9. TV Entertainment Unit
        if any(w in text_lower for w in [
            "tv unit", "tv cabinet", "tv stand", "tv console", "tv panel", "entertainment unit",
            "ટીવી", "ટીવી યુનિટ", "टीवी यूनिट", "टीवी"
        ]):
            matched_items.append("TV Entertainment Unit")

        # 10. Pooja Mandir
        if any(w in text_lower for w in [
            "mandir", "pooja", "pooja mandir", "temple", "devghar", "mandir unit",
            "મંદિર", "પૂજા", "પૂજા મંદિર", "मंदिर", "पूजा", "पूजा घर", "देवघर"
        ]):
            matched_items.append("Pooja Mandir")

        # 11. Study Table / Bookshelf
        if any(w in text_lower for w in [
            "bookshelf", "book shelf", "bookcase", "study table", "study desk", "office table",
            "ચોપડીઓ", "ડેસ્ક", "किताबों की अलमारी", "स्टडी टेबल"
        ]):
            matched_items.append("Bookshelf & Study Table")

        # 12. Shoe Cabinet
        if any(w in text_lower for w in [
            "shoe rack", "shoe cabinet", "shoes rack", "ચંપલ સ્ટેન્ડ", "जूता स्टैंड", "शू रैक"
        ]):
            matched_items.append("Shoe Cabinet")

        # Regex fallback for generic furniture requests (e.g. "i want to make bar cabinet")
        if not matched_items:
            intent_match = re.search(
                r"(?:want to make|want to build|looking to make|looking for|need to make|need|banana hai|banani hai|banwani hai|banwana hai|banavvu che|banavvi che)\s+([a-zA-Z\s]{3,30})",
                text_lower
            )
            if intent_match:
                extracted = intent_match.group(1).strip()
                extracted = re.sub(r"\b(?:a|an|the|some|one|two|three|new|custom|wood|wooden)\b", "", extracted).strip()
                if extracted and len(extracted) >= 3 and not any(ex in extracted for ex in ["appointment", "visit", "measurement", "call"]):
                    matched_items.append(extracted.title())

        # Update session with matched items
        dim_in_current_text = bool(
            re.search(r"(\d+(?:\.\d+)?\s*(?:x|X|×|\*|by|બાય|बाय)\s*\d+)", text_lower)
            or re.search(r"\b(\d+)\s*[-]?\s*(?:seater|seat|sofa|સોફા|सोफा|સીટર|सीटर)\b", text_lower)
            or any(k in text_lower for k in ["king size", "queen size", "feet", "ft", "inch", "l-shape", "l shape"])
        )
        if matched_items:
            if len(matched_items) == 1:
                new_project = matched_items[0]
                if session.project_type != new_project:
                    session.project_type = new_project
                    if not dim_in_current_text:
                        session.dimensions = None  # Reset old dimensions when customer asks for a new item!
                    mat_in_curr = any(kw in text_lower for kw in MATERIALS_MAP)
                    if not mat_in_curr:
                        session.preferred_materials = []  # Reset old materials when customer switches project!
                    if not any(nt in text_lower for nt in NO_TIME_KEYWORDS):
                        session.consultation_mode = "in_person"
            else:
                session.project_type = " & ".join(matched_items)
                if not dim_in_current_text:
                    session.dimensions = None

        # Dimensions detection (e.g. 10x8, 10x8 ft, 10 ft by 8 ft, 10*20, 10×10, 100 sqft, 3 seater, 3 sofa, 6 seater, 7x3)
        multi_opts = parse_all_dimension_options(text_lower, session.dimensions)
        if len(multi_opts) >= 2:
            session.dimensions = f"{multi_opts[0]['raw']} or {multi_opts[1]['raw']}"
        else:
            dim_match = re.search(
                r"(\d+(?:\.\d+)?\s*(?:ft|feet|inch|in|m|meter|ફૂટ|ફીટ|फुट|फीट)?\s*(?:x|X|×|\*|by|બાય|बाय)\s*\d+(?:\.\d+)?\s*(?:ft|feet|inch|in|m|meter|ફૂટ|ફીટ|फुट|फीट)?)",
                text_lower
            )
            sqft_match = re.search(
                r"\b(\d+(?:\.\d+)?)\s*(?:sqft|sq\.ft|sq\s*ft|square\s*feet|ચોરસ\s*ફૂટ|સ્ક્વેર\s*ફીટ|સ્ક્વેર\s*ફૂટ|स्क्वायर\s*फीट|वर्ग\s*फुट)\b",
                text_lower
            )
            if dim_match:
                session.dimensions = dim_match.group(0).strip().replace("×", "x").replace("X", "x")
                d_info = parse_dimension_details(session.dimensions, text_lower)
                session.interpreted_height = d_info.get("length")
                session.interpreted_width = d_info.get("width")
                session.calculated_area_sqft = d_info.get("sqft")
                session.dimension_unit = d_info.get("unit", "ft")
                session.unit_confirmed = d_info.get("unit_specified", False)
            elif sqft_match:
                session.dimensions = f"{sqft_match.group(1)} sq.ft."
                session.calculated_area_sqft = float(sqft_match.group(1))
                session.dimension_unit = "sqft"
                session.unit_confirmed = True
            else:
                sofa_match = re.search(r"\b(\d+)\s*[-]?\s*(?:seater|seat|sofa|સોફા|सोफा|સીટર|सीटर)\b", text_lower)
                chair_match = re.search(r"\b(\d+)\s*[-]?\s*(?:chairs?|khurshi|kursi|कुर्सी|ખુરશી|ખુરશીઓ|कुर्सियां|कुर्सियाँ)\b", text_lower)
                if chair_match:
                    cq = int(chair_match.group(1))
                    session.dimensions = f"{cq} Chairs"
                elif sofa_match:
                    sc = int(sofa_match.group(1))
                    if sc in (1, 2, 3):
                        session.dimensions = f"{sc}-Seater" if sc == 3 else "3-Seater"
                    elif sc in (4, 5):
                        session.dimensions = "5-Seater (3+1+1)"
                    elif sc in (6, 7):
                        session.dimensions = "6-Seater (approx 6ft x 3ft)"
                    elif sc >= 8:
                        session.dimensions = "8-Seater (approx 8ft x 3.5ft)"
                elif any(k in text_lower for k in ["l-shape", "l shape", "corner sofa"]):
                    session.dimensions = "L-Shape Sectional"
                elif any(k in text_lower for k in ["king size", "king bed", "કિંગ સાઈઝ", "किंग साइज"]):
                    session.dimensions = "King Size (approx 6.5ft x 6ft)"
                elif any(k in text_lower for k in ["queen size", "queen bed", "ક્વીન સાઈઝ", "क्वीन साइज"]):
                    session.dimensions = "Queen Size (approx 6.5ft x 5ft)"

        # Follow-up Unit Confirmation detection
        unit_confirm_match = re.search(r"\b(?:feet|ft|foot|'|inch|inches|in|\"|mm|meter|meters|m|ફૂટ|ફીટ|फुट|फीट)\b", text_lower)
        if unit_confirm_match and session.dimensions and not getattr(session, "unit_confirmed", False):
            u_word = unit_confirm_match.group(0)
            if u_word in ["inch", "inches", "in", "\""]:
                session.dimension_unit = "inch"
            elif u_word == "mm":
                session.dimension_unit = "mm"
            elif u_word in ["meter", "meters", "m"]:
                session.dimension_unit = "meter"
            else:
                session.dimension_unit = "ft"
            session.unit_confirmed = True
            d_info = parse_dimension_details(session.dimensions, f"{session.dimensions} {session.dimension_unit}")
            session.calculated_area_sqft = d_info.get("sqft")

        # Materials detection
        for kw, mat_name in MATERIALS_MAP.items():
            if kw in text_lower and mat_name not in session.preferred_materials:
                session.preferred_materials.append(mat_name)

        # Appointment / Scheduling intent detection (including multilingual words & typos)
        is_no_dim_meta = any(
            k in text_lower for k in [
                "don't know measurement", "dont know measurement", "no measurement", "don't know size",
                "dont know size", "no idea of size", "no idea about size", "not sure about size",
                "don't have size", "dont have size", "no measurements", "don't know measurements", "dont know measurements",
                "do not know measurement", "do not know measurements",
                "માપ નથી ખબર", "સાઇઝ નથી ખબર", "માપ ખબર નથી", "નાપ નથી ખબર", "સાંઈઝ ખબર નથી", "નાપ નથી",
                "નાપનું ધ્યાન નથી", "નાપ નથી જાણતો", "નાપ નથી જાણતી",
                "नाप नहीं पता", "साइज़ नहीं पता", "नाप का अंदाज़ा नहीं", "नाप नहीं है", "साइज नहीं मालूम", "नाप का पता नहीं", "माप नथी"
            ]
        )
        scheduling_keywords = {
            "visit", "appointment", "booking",
            "schedule", "sechudel", "schedul", "skedule", "slot", "slots",
            "મુલાકાત", "વિઝિટ",
            "मुलाकात", "विज़िट"
        }
        explicit_visit_phrases = [
            "site visit", "laser measurement", "come over", "come to our", "come to my",
            "come home", "visit home", "visit my home", "visit our home", "visit us",
            "book visit", "schedule visit", "book appointment", "schedule appointment",
            "book a visit", "schedule a visit", "book a slot", "schedule a slot",
            "ghar aao", "ghar aaiye", "ghar aa jao", "ghar aa jaiye",
            "ghare aavo", "ghare aavjo", "ghare aavi sako", "ghare aavi shaksho",
            "રૂબરૂ મુલાકાત", "રૂબરૂ મળો", "નાપ લેવા આવો", "નાપ લેવા આવી શકો",
            "घर आ जाओ", "घर आओ", "घर आइए", "घर आ जाइए", "घर आ सकते", "नाप लेने आओ", "नाप लेने आ जाइए", "नाप लेने आ सकते", "विज़िट बुक"
        ]
        affirmative_words = {
            "yes", "yeah", "yep", "sure", "ok", "okay", "yup", "done", "please", "pls",
            "confirm", "confirmed", "go ahead", "why not", "sounds good", "perfect",
            "haa", "ha", "haan", "han", "hnn", "theek", "achha", "bilkul", "avashya",
            "હા", "હાજી", "ચાલશે", "બરાબર", "પાક્કું", "ચોક્કસ",
            "हाँ", "हां", "हाँजी", "ठीक है", "चलेगा", "पक्का", "ज़रूर", "अवश्य"
        }

        # Project stage detection (new home vs renovation)
        if any(w in text_lower for w in ["new home", "new flat", "possession", "નવું ઘર", "નવો ફ્લેટ", "नया घर", "नया फ्लैट"]):
            if "project_stage: new_home" not in session.notes:
                session.notes.append("project_stage: new_home")
        elif any(w in text_lower for w in ["renovation", "remodel", "redesign", "જૂનું ઘર", "રિનોવેશન", "पुराना घर", "रेनोवेशन"]):
            if "project_stage: renovation" not in session.notes:
                session.notes.append("project_stage: renovation")

        # Budget detection using robust Indian currency parser (e.g. ₹1.5 lakh -> 150000, 2.5 lakh, 15000, 15k)
        parsed_b = parse_indian_currency_budget(user_text)
        if parsed_b:
            session.customer_budget = parsed_b
            session.negotiation_stage = "bargaining"

        # No time / Cannot visit / Prefers chat confirmation detection
        if any(nt in text_lower for nt in NO_TIME_KEYWORDS):
            session.consultation_mode = "virtual"

        # Check if customer mentions sharing / sending photos
        if is_cannot_send_photo(text_lower):
            session.consultation_mode = "in_person"
            if "customer_shared_photos" in session.notes:
                session.notes.remove("customer_shared_photos")
            if "cannot_send_photos" not in session.notes:
                session.notes.append("cannot_send_photos")
        else:
            photos_shared_keywords = [
                "sent photo", "sent photos", "sent pics", "sending photos", "attached photo",
                "here are photos", "here are the photos", "here is the photo", "here are pics",
                "here are the pics", "check this picture", "check this photo",
                "photo bhej diya", "photo bheja", "photo bhej raha", "photo moklya", "photo moklu",
                "ફોટા મોકલ્યા", "ફોટો મોકલ્યો", "ફોટો મોકલું", "ફોટા મોકલો",
                "फोटो भेज दिया", "फोटो भेजी", "फोटो भेज दी", "फोटो भेजा"
            ]
            if bool(re.search(r"(?:sent|send|sending|attached|share|sharing|bhej|mokl)\w*\s*(?:the\s*)?(?:photos?|pics?|pictures?|images?|design|ફોટા|ફોટો|फोटो)", text_lower)) or any(ps in text_lower for ps in photos_shared_keywords):
                session.consultation_mode = "virtual"
                if "customer_shared_photos" not in session.notes:
                    session.notes.append("customer_shared_photos")

        # Check if previous agent turn offered a measurement visit
        prev_agent_offered_visit = False
        for turn in reversed(session.history[:-1]):
            if turn.get("role") == "model":
                prev_text = turn.get("text", "").lower()
                if any(k in prev_text for k in [
                    "visit", "schedule", "measurement", "slot", "workshop", "માપણી", "મુલાકાત", "નાપ", "વિઝિટ",
                    "to your site", "bring fabric", "bring timber", "bring physical", "samples", "swatches",
                    "घर आएं", "घर आए", "घर आकर", "घर आ सकते", "सैंपल", "सैंपल्स", "विज़िट", "नाप लेने", "नाप लेकर", "लेआउट",
                    "ઘરે આવીએ", "ઘરે આવો", "સેમ્પલ", "સેમ્પલ્સ", "શનિવારે", "રવિવારે", "શનિવાર", "રવિવાર",
                    "शनिवार", "रविवार", "saturday at", "sunday at", "which slot", "કયો સમય", "कौन सा समय"
                ]):
                    prev_agent_offered_visit = True
                break

        affirming_phrases = [
            "haa aa jaiye", "ha aa jaiye", "haan aa jaiye", "aa jaiye", "aa jao", "aao ji",
            "aaiye", "aaiye ji", "ghar aa jao", "ghar aao", "ghar aaiye", "ghar aa jaiye",
            "ha aavo", "haa aavo", "aavo ji", "aavjo", "aavo", "ghare aavo", "ghare aavjo",
            "haa chalega", "ha chalega", "haan chalega", "chalega ji", "chalega", "chalse", "chalshe", "chalshe ji",
            "yes please", "sure come", "come home", "come over", "please come", "come on saturday",
            "come on sunday", "bhej do", "bhejo", "bhejiye", "aajao", "aajaiye", "ha bhai", "haa bhai",
            "yes come", "ok come", "okay come"
        ]
        has_affirming_phrase = any(phrase in text_lower for phrase in affirming_phrases)

        has_scheduling_word = (not is_no_dim_meta) and (
            bool(words.intersection(scheduling_keywords)) or any(
                k in text_lower for k in explicit_visit_phrases
            )
        )
        is_affirming_visit = (prev_agent_offered_visit and bool(words.intersection(affirmative_words))) or (prev_agent_offered_visit and has_affirming_phrase)

        if (has_scheduling_word or is_affirming_visit or has_affirming_phrase) and not is_no_dim_meta:
            if session.appointment_status == "none":
                session.appointment_status = "requested"
            if not session.appointment_slot:
                if any(w in text_lower for w in ["sunday", "રવિવાર", "रविवार", "4 pm", "સાંજે", "शाम"]):
                    session.appointment_slot = "રવિવારે સાંજે 4:00 વાગ્યે (Sunday 4:00 PM)" if session.language == "gu" else ("रविवार शाम 4:00 बजे (Sunday 4:00 PM)" if session.language == "hi" else "Sunday at 4:00 PM")
                else:
                    session.appointment_slot = "શનિવારે સવારે 11:30 વાગ્યે (Saturday 11:30 AM)" if session.language == "gu" else ("शनिवार सुबह 11:30 बजे (Saturday 11:30 AM)" if session.language == "hi" else "Saturday at 11:30 AM")

        # Check specific day / time slots with dynamic custom time parsing
        custom_slot = parse_custom_slot_time(user_text, session.language)
        if custom_slot:
            if session.appointment_status != "confirmed":
                session.appointment_status = "requested"
            session.appointment_slot = custom_slot

        # Address / Location detection
        has_slot_time = bool(parse_custom_slot_time(user_text, session.language)) or any(w in words for w in ["saturday", "sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "weekend", "tomorrow", "morning", "evening", "શનિવાર", "રવિવાર", "શનિવારે", "રવિવારે", "शनिवार", "रविवार"]) or any(t in text_lower for t in ["11:30", "11 am", "4 pm", "10 am", "4:00", "1:00", "1pm", "2 pm", "3 pm", "5 pm", "12:00", "2:00"])
        is_carpentry_turn = (
            is_no_dim_meta
            or bool(matched_items)
            or bool(re.search(
                r"\b(?:bed|beds|palang|king|queen|hydraulic|cabinet|cabinets|cabinate|cabinates|wardrobe|cupboard|almirah|kabaat|sofa|sofas|chair|chairs|khurshi|kursi|table|mej|dining|kitchen|rasoi|door|doors|darwaza|window|windows|khidki|bari|mandir|temple|pooja|tv unit|bookshelf|shelf|shelves|furniture|ply|plywood|marine ply|teak|sheesham|sagwan|laminate|acrylic|pu polish|finish|veneer)\b",
                text_lower,
            ))
            or bool(re.search(r"(\d+(?:\.\d+)?\s*(?:x|X|×|\*|by|બાય|बाय)\s*\d+)", text_lower))
            or bool(re.search(r"\b(\d+)\s*[-]?\s*(?:seater|seat|sofa|chair|chairs|khidki|window|door)\b", text_lower))
            or any(w in words for w in ["want", "make", "build", "need", "cost", "price", "rate", "bhav", "kitna", "ketla"])
        )
        has_detected_address = (not is_carpentry_turn) and (
            has_address_marker(user_text)
            or (
                session.appointment_status == "requested"
                and not has_affirming_phrase
                and not bool(words.intersection(affirmative_words))
                and not has_scheduling_word
                and not has_slot_time
                and not is_no_dim_meta
                and not any(c in text_lower for c in ["cancel", "nahi aana", "rehne do", "nathi joiye", "nathi karvu", "dont want", "no thanks", "stop", "don't", "dont", "know", "idea", "not sure"])
                and not any(q in text_lower for q in ["price", "cost", "rate", "bhav", "kitna", "ketla", "final price", "last price", "discount", "which", "what", "how", "who", "when", "kem", "su", "kya"])
                and not words.issubset({"hi", "hello", "hey", "namaste", "kem", "cho", "good", "morning", "evening"})
                and (
                    has_address_marker(user_text)
                    or bool(detect_ahmedabad_locality(user_text))
                    or (any(c.isdigit() for c in user_text) and ("," in user_text or "-" in user_text))
                )
            )
        )
        if has_detected_address:
            session.appointment_status = "confirmed"
            session.just_confirmed_booking = True
            clean_addr = user_text.strip()
            session.site_address = clean_addr
            if not session.appointment_slot:
                session.appointment_slot = "શનિવારે સવારે 11:30 વાગ્યે (Saturday 11:30 AM)" if session.language == "gu" else ("शनिवार सुबह 11:30 बजे (Saturday 11:30 AM)" if session.language == "hi" else "Saturday at 11:30 AM")
            if not any(n.startswith("address:") for n in session.notes):
                session.notes.append(f"address: {clean_addr}")

    def _generate_fallback_response(self, session: CustomerSession, user_text: str) -> str:
        """Intelligent offline Master Carpenter response generator with multi-turn multilingual state."""
        text_lower = user_text.lower()
        clean_tokens = set(re.sub(r"[^\w\s\u0900-\u097F\u0A80-\u0AFF]", " ", text_lower).split())
        words = set(re.findall(r"\b\w+\b", text_lower)).union(clean_tokens)
        lang = getattr(session, "language", "en") or "en"

        # Extract caller name for personal addressing (filter out invalid / placeholder names)
        caller_name = session.customer_name or ""
        first_name = ""
        invalid_names = {
            "others", "other", "customer", "client", "user", "admin", "contact",
            "unknown", "test", "demo", "none", "null", "false", "true", "undefined",
            "whatsapp", "someone", "person", "guest", "friend", "caller", "profile"
        }
        if caller_name:
            raw_first = caller_name.split()[0].strip()
            clean_n = re.sub(r"[^a-zA-Z\u0900-\u097F\u0A80-\u0AFF]", "", raw_first)
            if clean_n and len(clean_n) >= 2 and clean_n.lower() not in invalid_names and not clean_n.lower().startswith("client"):
                first_name = clean_n

        if lang == "gu":
            name_title = f"{first_name}જી" if first_name else "જી"
        elif lang == "hi":
            name_title = f"{first_name} जी" if first_name else "जी"
        else:
            name_title = f"{first_name} ji" if first_name else "Ji"

        # Check previous turn context
        prev_agent_msg = ""
        for turn in reversed(session.history[:-1]):
            if turn.get("role") == "model":
                prev_agent_msg = turn.get("text", "").lower()
                break

        visit_offer_keywords = [
            "visit", "schedule", "measurement", "slot", "workshop", "માપણી", "મુલાકાત", "નાપ", "વિઝિટ",
            "to your site", "bring fabric", "bring timber", "bring physical", "samples", "swatches",
            "घर आएं", "घर आए", "घर आकर", "घर आ सकते", "सैंपल", "सैंपल्स", "विज़िट", "नाप लेने", "नाप लेकर", "लेआउट",
            "ઘરે આવીએ", "ઘરે આવો", "સેમ્પલ", "સેમ્પલ્સ", "શનિવારે", "રવિવારે", "શનિવાર", "રવિવાર",
            "शनिवार", "रविवार", "saturday at", "sunday at", "which slot", "કયો સમય", "कौन सा समय"
        ]
        prev_agent_offered_visit = any(k in prev_agent_msg for k in visit_offer_keywords)

        is_no_dimensions_query = any(
            k in text_lower for k in [
                "don't know measurement", "dont know measurement", "no measurement", "don't know size",
                "dont know size", "no idea of size", "no idea about size", "not sure about size",
                "don't have size", "dont have size", "no measurements", "don't know measurements", "dont know measurements",
                "માપ નથી ખબર", "સાઇઝ નથી ખબર", "માપ ખબર નથી", "નાપ નથી ખબર", "સાંઈઝ ખબર નથી", "નાપ નથી",
                "નાપનું ધ્યાન નથી", "નાપ નથી જાણતો", "નાપ નથી જાણતી",
                "नाप नहीं पता", "साइज़ नहीं पता", "नाप का अंदाज़ा नहीं", "नाप नहीं है", "साइज नहीं मालूम", "नाप का पता नहीं", "माप नथी"
            ]
        )

        scheduling_keywords = {
            "visit", "appointment", "booking",
            "schedule", "sechudel", "schedul", "skedule", "slot", "slots",
            "મુલાકાત", "વિઝિટ",
            "मुलाकात", "विज़िट"
        }
        explicit_visit_phrases = [
            "site visit", "laser measurement", "come over", "come to our", "come to my",
            "come home", "visit home", "visit my home", "visit our home", "visit us",
            "book visit", "schedule visit", "book appointment", "schedule appointment",
            "book a visit", "schedule a visit", "book a slot", "schedule a slot",
            "ghar aao", "ghar aaiye", "ghar aa jao", "ghar aa jaiye",
            "ghare aavo", "ghare aavjo", "ghare aavi sako", "ghare aavi shaksho",
            "રૂબરૂ મુલાકાત", "રૂબરૂ મળો", "નાપ લેવા આવો", "નાપ લેવા આવી શકો",
            "घर आ जाओ", "घर आओ", "घर आइए", "घर आ जाइए", "घर आ सकते", "नाप लेने आओ", "नाप लेने आ जाइए", "नाप लेने आ सकते", "विज़िट बुक"
        ]
        affirmative_words = {
            "yes", "yeah", "yep", "sure", "ok", "okay", "yup", "done", "please", "pls",
            "confirm", "confirmed", "go ahead", "why not", "sounds good", "perfect",
            "haa", "ha", "haan", "han", "hnn", "theek", "achha", "bilkul", "avashya",
            "હા", "હાજી", "ચાલશે", "બરાબર", "પાક્કું", "ચોક્કસ",
            "हाँ", "हां", "हाँजी", "ठीक है", "चलेगा", "पक्का", "ज़रूर", "अवश्य"
        }
        affirming_phrases = [
            "haa aa jaiye", "ha aa jaiye", "haan aa jaiye", "aa jaiye", "aa jao", "aao ji",
            "aaiye", "aaiye ji", "ghar aa jao", "ghar aao", "ghar aaiye", "ghar aa jaiye",
            "ha aavo", "haa aavo", "aavo ji", "aavjo", "aavo", "ghare aavo", "ghare aavjo",
            "haa chalega", "ha chalega", "haan chalega", "chalega ji", "chalega", "chalse", "chalshe", "chalshe ji",
            "yes please", "sure come", "come home", "come over", "please come", "come on saturday",
            "come on sunday", "bhej do", "bhejo", "bhejiye", "aajao", "aajaiye", "ha bhai", "haa bhai",
            "yes come", "ok come", "okay come", "sounds good", "works for me", "fine with me"
        ]
        has_affirming_phrase = any(phrase in text_lower for phrase in affirming_phrases)
        courtesy_words = {
            "thank", "thanks", "thx", "thankyou", "bye", "goodbye",
            "આભાર", "ધન્યવાદ", "ધન્યવાદ જી",
            "धन्यवाद", "शुक्रिया"
        }

        user_is_scheduling = (not is_no_dimensions_query) and (
            bool(words.intersection(scheduling_keywords)) or any(
                k in text_lower for k in explicit_visit_phrases
            )
        )
        user_is_affirming = (bool(words.intersection(affirmative_words)) or has_affirming_phrase) and (
            prev_agent_offered_visit or session.appointment_status == "requested"
        )
        has_time_slot = bool(parse_custom_slot_time(user_text, lang)) or any(w in words for w in ["saturday", "sunday", "monday", "tuesday", "wednesday", "thursday", "friday", "weekend", "tomorrow", "morning", "evening", "શનિવાર", "રવિવાર", "શનિવારે", "રવિવારે", "शनिवार", "रविवार"]) or any(t in text_lower for t in ["11:30", "11 am", "4 pm", "10 am", "4:00", "1:00", "1pm", "2 pm", "3 pm", "5 pm", "12:00", "2:00"])
        is_carpentry_turn = (
            is_no_dimensions_query
            or bool(re.search(
                r"\b(?:bed|beds|palang|king|queen|hydraulic|cabinet|cabinets|cabinate|cabinates|wardrobe|cupboard|almirah|kabaat|sofa|sofas|chair|chairs|khurshi|kursi|table|mej|dining|kitchen|rasoi|door|doors|darwaza|window|windows|khidki|bari|mandir|temple|pooja|tv unit|bookshelf|shelf|shelves|furniture|ply|plywood|marine ply|teak|sheesham|sagwan|laminate|acrylic|pu polish|finish|veneer)\b",
                text_lower,
            ))
            or bool(re.search(r"(\d+(?:\.\d+)?\s*(?:x|X|×|\*|by|બાય|बाय)\s*\d+)", text_lower))
            or bool(re.search(r"\b(\d+)\s*[-]?\s*(?:seater|seat|sofa|chair|chairs|khidki|window|door)\b", text_lower))
            or any(w in words for w in ["want", "make", "build", "need", "cost", "price", "rate", "bhav", "kitna", "ketla"])
        )
        is_slot_selection = bool(has_time_slot) and (
            any(w in text_lower for w in ["is good", "sounds good", "works", "fine", "ok", "okay", "confirm", "confirmed", "suits", "chalse", "chalshe", "barabar", "theek", "chalega", "pakka", "aavo", "aaiye", "done"])
            or prev_agent_offered_visit
            or session.appointment_status == "requested"
        )
        has_address = (not is_carpentry_turn) and (
            has_address_marker(user_text)
            or (
                session.appointment_status == "requested"
                and not has_affirming_phrase
                and not bool(words.intersection(affirmative_words))
                and not user_is_scheduling
                and not has_time_slot
                and not is_no_dimensions_query
                and not any(c in text_lower for c in ["cancel", "nahi aana", "rehne do", "nathi joiye", "nathi karvu", "dont want", "no thanks", "stop", "don't", "dont", "know", "idea", "not sure"])
                and not any(q in text_lower for q in ["price", "cost", "rate", "bhav", "kitna", "ketla", "final price", "last price", "discount", "which", "what", "how", "who", "when", "kem", "su", "kya"])
                and not words.issubset({"hi", "hello", "hey", "namaste", "kem", "cho", "good", "morning", "evening"})
                and (
                    has_address_marker(user_text)
                    or bool(detect_ahmedabad_locality(user_text))
                    or (any(c.isdigit() for c in user_text) and ("," in user_text or "-" in user_text))
                )
            )
        )

        # 0a. Marketing opt-out (STOP, unsubscribe)
        if text_lower.strip() in ["stop", "unsubscribe", "optout", "opt out", "stop promo", "stop messages", "cancel promo", "don't message", "dont message"]:
            session.opted_out = True
            if lang == "gu":
                return "તમને અમારા માર્કેટિંગ અપડેટ્સ અને પ્રોમો મેસેજીસમાંથી અનસબ્સ્ક્રાઇબ કરી દેવામાં આવ્યા છે. જો ભવિષ્યમાં કોઈ પણ ફર્નિચરનું કામ હોય, તો તમે અહીં ગમે ત્યારે મેસેજ કરી શકો છો! 🙏🪵"
            elif lang == "hi":
                return "आपको हमारे मार्केटिंग अपडेट्स और प्रोमो मैसेजेस से अनसब्सक्राइब कर दिया गया है। भविष्य में किसी भी फर्नीचर या कारपेंट्री काम के लिए आप कभी भी यहाँ मैसेज कर सकते हैं! 🙏🪵"
            return "You have been successfully unsubscribed from our marketing updates. You can still message us here anytime if you have any custom furniture or woodworking questions! 🙏🪵"

        # 0b. Explicit Human Artisan Handover Request
        if any(h in text_lower for h in ["talk to human", "speak to human", "real person", "speak to rajesh", "talk to rajesh", "call me", "speak with carpenter", "human agent", "માનવ", "રૂબરૂ વાત", "बात करनी है"]):
            session.human_handover = True
            session.lead_status = "HUMAN_HANDOVER"
            if lang == "gu":
                return f"ચોક્કસ {name_title}! 🙏 મેં માસ્ટર કારીગર રાજેશ શર્માને સીધી જાણ કરી દીધી છે. તેઓ ટૂંક સમયમાં તમને તમારા વોટ્સએપ નંબર પર રૂબરૂ કૉલ કરશે. તમે અમારા અંબાવાડી વર્કશોપ પર પણ +91 98250 12345 પર સંપર્ક કરી શકો છો! 🪵✨"
            elif lang == "hi":
                return f"बिल्कुल {name_title}! 🙏 मैंने मास्टर कारीगर राजेश शर्मा जी को सूचित कर दिया है। वे शीघ्र ही आपको सीधे कॉल करेंगे। आप हमारे अंबावाड़ी वर्कशॉप पर +91 98250 12345 पर भी संपर्क कर सकते हैं! 🪵✨"
            return f"Certainly {name_title}! 🙏 I have notified our master artisan Rajesh Sharma directly. He will personally call or message you on this WhatsApp number shortly. You can also reach him at our Ambawadi workshop directly on +91 98250 12345! 🪵✨"

        # 0c. Appointment Cancellation with reason
        if any(c in text_lower for c in ["cancel visit", "cancel our visit", "cancel appointment", "cancel the visit", "cancel booking", "વિઝિટ કેન્સલ", "મુલાકાત રદ", "વિઝિટ રદ", "विज़िट कैंसिल", "विज़िट रद्द", "अपॉइंटमेंट कैंसिल", "अपॉइंटमेंट रद्द"]):
            session.appointment_status = "cancelled"
            if lang == "gu":
                return f"બિલકુલ કોઈ વાંધો નહીં {name_title}! 🙏 તમારી મુલાકાત કેન્સલ કરી દેવામાં આવી છે. અમે સંપૂર્ણ સમજી શકીએ છીએ. જો ભવિષ્યમાં ક્યારેય પણ ફર્નિચરનું કામ હોય તો તમે અહીં ગમે ત્યારે સંપર્ક કરી શકો છો! 🪵✨"
            elif lang == "hi":
                return f"बिल्कुल कोई बात नहीं {name_title}! 🙏 आपकी विज़िट कैंसिल कर दी गई है। हम पूरी तरह समझ सकते हैं। भविष्य में जब भी आपको कोई फर्नीचर का काम हो, आप कभी भी हमें संपर्क कर सकते हैं! 🪵✨"
            return f"No problem at all {name_title}! 🙏 We have cancelled your site visit as requested. We completely understand. Feel free to reach back out anytime in the future for any custom woodworking! 🪵✨"

        # 1. Post-Booking Confirmation Courtesy (only when customer is closing after confirmation)
        has_question_or_inquiry = (
            "?" in user_text
            or any(q in words for q in [
                "which", "what", "how", "who", "why", "when", "where", "can", "could", "will", "would", "is", "are",
                "su", "shu", "kya", "kem", "kaun", "kaisa", "kaisi", "kaise", "kitna", "ketla",
                "કયું", "શું", "કેમ", "ક્યારે", "ક્યાં", "કેટલા", "કઈ", "કયો",
                "कौन", "क्या", "कैसा", "कैसी", "कैसे", "कितना", "कब", "कहाँ"
            ])
        )
        has_material_or_carpentry_keyword = bool(
            re.search(
                r"\b(?:material|meatrial|matrial|metrial|meterial|wood|ply|plywood|marine|teak|sagwan|sheesham|laminate|acrylic|pu|polish|veneer|sofa|bed|kitchen|wardrobe|table|chair|door|window|mandir|cabinet|sample|samples|swatch|swatches|cost|price|rate|bhav|લાકડું|સાગવાન|મરીન|પ્લાય|લેમિનેટ|મટિરિયલ|ભાવ|ખર્ચ|કિંમત|लकड़ी|सागवान|प्लाई|लैमिनेट|मटेरियल|दाम|खर्च|कीमत)\b",
                text_lower,
            )
        )
        is_courtesy_close = (
            (bool(words.intersection(courtesy_words)) or any(c in text_lower for c in [
                "thank you", "thanks", "theek hai", "thik hai", "theek", "thik",
                "આભાર", "ધન્યવાદ", "धन्यवाद", "शुक्रिया", "ठीक है", "ok thank you", "okay thanks", "ok thanks"
            ]))
            and not has_question_or_inquiry
            and not has_material_or_carpentry_keyword
            and not has_time_slot
            and not has_address
            and len(words) <= 5
        )
        if session.appointment_status == "confirmed" and is_courtesy_close:
            slot_str = session.appointment_slot or "your scheduled appointment"
            if lang == "gu":
                return (
                    f"તમારો ખૂબ ખૂબ આભાર! 🙏 તમારી લેસર માપણી મુલાકાત *{slot_str}* માટે પાકી થઈ ગઈ છે.\n\n"
                    f"કોઈ પણ ફોટો કે ડિઝાઇન રેફરન્સ હોય તો અહીં ગમે ત્યારે મોકલી શકો છો. મળીએ છીએ! 🪵✨"
                )
            elif lang == "hi":
                return (
                    f"आपका बहुत-बहुत धन्यवाद! 🙏 आपकी लेज़र मेज़रमेंट विज़िट *{slot_str}* के लिए पक्की हो चुकी है।\n\n"
                    f"कोई भी फोटो या डिज़ाइन रेफरेंस हो तो आप यहां कभी भी भेज सकते हैं। आपसे मिलने की प्रतीक्षा रहेगी! 🪵✨"
                )
            return (
                f"You're very welcome! 🙏 Everything is set for your laser measurement visit on *{slot_str}*.\n\n"
                f"Feel free to share any photo references or design ideas here anytime before we arrive. Looking forward to meeting you! 🪵✨"
            )

        # 1a. Customer CANNOT send photos / upload failed / cannot show pic
        if is_cannot_send_photo(text_lower) or "cannot_send_photos" in session.notes:
            if "cannot_send_photos" in session.notes:
                session.notes.remove("cannot_send_photos")
            if lang == "gu":
                return (
                    f"બિલકુલ ચિંતા કરશો નહીં {name_title}! 🙏 જો ફોટા અપલોડ ન થઈ શકતા હોય કે ન મોકલી શકો, તો કોઈ વાંધો નથી.\n\n"
                    f"તમે ફક્ત આટલું જણાવી શકો છો:\n"
                    f"1. 📏 *અંદાજિત માપ*: રૂમ કે દીવાલની અંદાજિત લંબાઈ અને ઊંચાઈ (ફૂટ અથવા ઈંચમાં)\n"
                    f"2. 🪵 *પસંદગીનું લાકડું/ફિનિશ*: સાગવાન, શીશમ, કે મરીન પ્લાય + લેમિનેટ/PU પોલિશ\n\n"
                    f"અથવા, અમારી માસ્ટર કારીગર ટીમ રૂબરૂ તમારા ઘરે આવીને એકદમ *ફ્રી લેઝર માપણી* કરી આપશે અને લાકડા/PU ફિનિશના અસલી સેમ્પલ્સ પણ બતાવશે! 📐🪵\n\n"
                    f"તમે અંદાજિત માપ જણાવવા માંગો છો, કે પછી અમે ફ્રી માપણી વિઝિટ ગોઠવી આપીએ? 😊"
                )
            elif lang == "hi":
                return (
                    f"कोई बात नहीं {name_title}! 🙏 अगर फोटो अपलोड नहीं हो पा रही है या भेजने में दिक्कत आ रही है, तो बिल्कुल चिंता मत कीजिए।\n\n"
                    f"आप बस इतना बता दीजिए:\n"
                    f"1. 📏 *अंदाज़न नाप*: कमरे या दीवार की लंबाई और ऊंचाई (फुट या इंच में)\n"
                    f"2. 🪵 *पसंदीदा मटेरियल*: सागवान, शीशम, या वाटरप्रूफ मरीन प्लाई + लैमिनेट/PU पॉलिश\n\n"
                    f"या फिर हमारी मास्टर कारिगर टीम आपके घर आकर *100% फ्री लेज़र से नाप* ले लेगी और साथ में लकड़ी व PU फिनिश के असली सैंपल्स भी दिखा देगी! 📐🪵\n\n"
                    f"क्या आप अंदाज़न नाप बताना चाहेंगे, या हम फ्री विज़िट का समय तय कर लें? 😊"
                )
            return (
                f"No worries at all {name_title}! 🙏 If you cannot upload or send photos right now, that is completely fine.\n\n"
                f"You can simply share:\n"
                f"1. 📏 *Approximate Dimensions*: Rough length and height of the wall/space in feet or inches\n"
                f"2. 🪵 *Preferred Material/Finish*: Solid Teak, Sheesham, or BWP Marine Ply with Laminate/PU polish\n\n"
                f"Alternatively, our master artisan team can visit your site for a *free laser measurement* and bring physical wood and PU finish swatches to your home! 📐🪵\n\n"
                f"Would you prefer sharing approximate dimensions, or should we schedule a quick free measurement visit? 😊"
            )

        # 1b. Customer shared room photos or design pictures
        has_sent_photos = not is_cannot_send_photo(text_lower) and (
            "customer_shared_photos" in session.notes or bool(re.search(r"(?:sent|send|sending|attached|share|sharing|bhej|mokl)\w*\s*(?:the\s*)?(?:photos?|pics?|pictures?|images?|design|ફોટા|ફોટો|फोटो)", text_lower)) or any(
                ps in text_lower for ps in [
                    "sent photo", "sent photos", "sent pics", "photo bhej", "photo mokl",
                    "photos mokl", "photo send", "pics send", "here is photo", "here are the photos", "here is the pic"
                ]
            )
        )
        if has_sent_photos:
            if lang == "gu":
                return (
                    f"ફોટા અને વિગતો મોકલવા બદલ ખૂબ ખૂબ આભાર! 📸✨\n\n"
                    f"અમારી માસ્ટર કારીગર ટીમ તમારી જગ્યા, સ્કીર્ટિંગ, સ્વિચબોર્ડ અને દરવાજાનું ઓપનિંગ ક્લીયરન્સ ચેક કરી રહી છે.\n\n"
                    f"📌 *ફોટો-આધારિત પ્રાથમિક અંદાજ (Confidence ~80%)*:\n"
                    f"• ફોટા પરથી અમે જગ્યાનો લેઆઉટ અને જરૂરી મટિરિયલ (સાગવાન/શીશમ કે 18mm IS 710 મરીન પ્લાય + લેમિનેટ) નો અંદાજ કાઢી શકીએ છીએ.\n"
                    f"• પરંતુ દીવાલનું ચોક્કસ લેવલ, મિલીમીટર માપ અને છુપી પાઇપલાઇન સામાન્ય ફોટા પરથી માપી શકાતી નથી.\n\n"
                    f"અમે ટૂંક સમયમાં ચેટમાં આઇટમવાઇઝ અંદાજિત કિંમત મોકલી આપીશું. ૧૦૦% પાક્કા ક્વોટેશન માટે, શું આપણે આ શનિવારે કે રવિવારે ૧૫ મિનિટની ફ્રી લેઝર માપણી મુલાકાત રાખીએ? 📐🪵"
                )
            elif lang == "hi":
                return (
                    f"फोटो और जानकारी भेजने के लिए बहुत-बहुत धन्यवाद! 📸✨\n\n"
                    f"हमारी मास्टर कारिगर टीम आपकी जगह, स्कर्टिंग, स्विचबोर्ड और दरवाजे का ओपनिंग क्लीयरेंस देख रही है।\n\n"
                    f"📌 *फोटो-आधारित प्रारंभिक अनुमान (Confidence ~80%)*:\n"
                    f"• फोटो से हम लेआउट और सही मटेरियल (सागवान/शीशम या 18mm IS 710 मरीन प्लाई + 1mm लैमिनेट) का अनुमान लगा सकते हैं।\n"
                    f"• लेकिन दीवार का सटीक लेवल, मिलीमीटर नाप और पाइपलाइन 2D फोटो से पूरी तरह नहीं नापी जा सकती।\n\n"
                    f"हम कुछ ही देर में चैट पर प्रारंभिक आइटमवाइज़ कोटेशन भेज देंगे। १००% पक्के कोटेशन के लिए क्या हम इस वीकेंड १५ मिनट की फ्री लेज़र नाप विज़िट रख लें? 📐🪵"
                )
            return (
                f"Thank you so much for sharing the photos! 📸✨\n\n"
                f"Our master artisan team is reviewing your space, skirting, electrical switchboard locations, and door swing clearances.\n\n"
                f"📌 *Photo-Based Assessment (Confidence ~80%)*:\n"
                f"• From your photos, we can assess spatial layout and suitable materials (Solid Teak/Sheesham vs 18mm IS 710 BWP Marine Ply with 1mm Laminate).\n"
                f"• Please note that wall plumb levels, millimeter curvature, and hidden plumbing cannot be verified from 2D photographs alone.\n\n"
                f"We will prepare an itemized quotation (indicative estimate) shortly! For a 100% firm guaranteed final quotation, would you like our master artisan to conduct a quick 15-minute free laser measurement visit this weekend? 📐🪵"
            )

        # 1c. Customer explicitly says no time to visit / is busy / prefers chat confirmation in current turn
        has_no_time_intent = any(nt in text_lower for nt in NO_TIME_KEYWORDS)
        has_dim_or_specs = bool(session.dimensions) or bool(
            re.search(r"(\d+(?:\.\d+)?\s*(?:ft|feet|inch|in|m|meter|ફૂટ|ફીટ|फुट|फीट)?\s*(?:x|X|×|\*|by|બાય|बाय)\s*\d+)", text_lower)
            or re.search(r"\b(\d+)\s*[-]?\s*(?:seater|seat|sofa|સીટર|सीटर|chairs?|doors?|windows?)\b", text_lower)
            or re.search(r"\b(\d+(?:\.\d+)?)\s*(?:sqft|sq\.ft|sq\s*ft|square\s*feet|ચોરસ\s*ફૂટ|સ્ક્વેર\s*ફીટ|स्क्वायर\s*फीट|वर्ग\s*फुट)\b", text_lower)
            or any(w in text_lower for w in ["seater", "king size", "queen size", "feet", "inch", "l-shape", "l shape"])
        )
        is_no_time = has_no_time_intent and not has_dim_or_specs and not has_sent_photos
        if is_no_time:
            session.consultation_mode = "virtual"
            p_name = session.project_type or "custom furniture"
            if lang == "gu":
                return (
                    f"બિલકુલ ચિંતા કરશો નહીં! 🙏 અમે સંપૂર્ણ સમજીએ છીએ કે તમારો સમય કીમતી છે. તમારે રૂબરૂ મુલાકાત માટે સમય કાઢવાની બિલકુલ જરૂર નથી — આપણે અહીં ચેટમાં જ તમારા *{p_name}* નું સંપૂર્ણ કામ ફાઇનલ કરી શકીએ છીએ! 📐✨\n\n"
                    f"સચોટ ક્વોટેશન અને 3D ડિઝાઇન તૈયાર કરવા માટે, કૃપા કરીને અહીં ચેટમાં આ ૪ વિગતો મોકલી આપો:\n"
                    f"1. 📸 *જગ્યા / દીવાલના ફોટા*: જ્યાં ફર્નિચર બનાવવું છે તેના ૨–૩ સ્પષ્ટ ફોટા અથવા નાનો વિડીયો (જેથી અમે સ્વિચબોર્ડ, સ્કીર્ટિંગ અને દરવાજાનું માપ સમજી શકીએ).\n"
                    f"2. 📏 *અંદાજિત માપ*: દીવાલ કે જગ્યાની લંબાઈ અને ઊંચાઈ (ફૂટ અથવા ઈંચમાં).\n"
                    f"3. 🖼️ *ડિઝાઇન રેફરન્સ*: તમારી પસંદગીનો કોઈ ફોટો, સ્કેચ કે Pinterest ડિઝાઇન જે તમે બનાવવા માંગો છો.\n"
                    f"4. 🪵 *પસંદગીનું મટિરિયલ*: ઓરિજિનલ સાગ/શીશમ લાકડું કે વોટરપ્રૂફ મરીન પ્લાય સાથે લેમિનેટ/PU પોલિશ.\n\n"
                    f"તમે આ ફોટા મોકલશો એટલે અમારી કારીગર ટીમ તરત જ ચેક કરીને પાક્કો હિસાબ અને પ્લાન અહીં જ મોકલી આપશે! 🪚✨"
                )
            elif lang == "hi":
                return (
                    f"बिल्कुल कोई बात नहीं! 🙏 हम समझते हैं कि आपका समय कीमती है। आपको विज़िट के लिए समय निकालने की ज़रूरत नहीं है — हम यहीं चैट पर ही आपके *{p_name}* का पूरा काम और कोटेशन तय कर सकते हैं! 📐✨\n\n"
                    f"पक्का कोटेशन और 3D डिज़ाइन बनाने के लिए, कृपया चैट में ये ४ चीजें भेज दीजिए:\n"
                    f"1. 📸 *कमरे / दीवार की फोटो*: जहाँ फर्नीचर बनना है, उस जगह की २–३ साफ फोटो या छोटा वीडियो (ताकि हम स्विचबोर्ड, स्कर्टिंग और दरवाज़े का क्लीयरेंस देख सकें)।\n"
                    f"2. 📏 *अंदाज़न नाप*: जगह की लंबाई और ऊंचाई (फीट या इंच में)।\n"
                    f"3. 🖼️ *डिज़ाइन रेफरेंस*: आपकी पसंद की कोई फोटो, स्केच या Pinterest डिज़ाइन जो आप बनवाना चाहते हैं।\n"
                    f"4. 🪵 *पसंदीदा मटेरियल*: सागवान/शीशम लकड़ी या वाटरप्रूफ मरीन प्लाई के साथ लैमिनेट/PU पॉलिश।\n\n"
                    f"जैसे ही आप फोटो भेजेंगे, हमारी मास्टर कारिगर टीम देखकर आपको पक्का कोटेशन यहीं भेज देगी! 🪚✨"
                )
            return (
                f"No problem at all! 🙏 We completely understand you are busy. You don't need to take time out for an in-person visit — we can finalize 100% of your *{p_name}* quotation right here in this chat! 📐✨\n\n"
                f"To prepare your exact itemized quote and 3D drawing, please share these 4 details:\n"
                f"1. 📸 *Room / Wall Photos*: 2–3 clear pictures or a quick video of the space where you want to place the furniture (so we can check skirting, switchboards, and door clearance).\n"
                f"2. 📏 *Approximate Measurements*: Rough length and height of the wall/floor in feet or inches.\n"
                f"3. 🖼️ *Design Reference*: Any photo, sketch, or Pinterest idea you have in mind.\n"
                f"4. 🪵 *Preferred Material*: Solid Teak / Sheesham vs BWP Marine Ply with Laminate/PU polish.\n\n"
                f"Once you send these photos, our master workshop team will review them and send you a firm price quote right here! 🪚✨"
            )

        # 2. Booking confirmed when customer provides a specific address or day/time slot with address
        if getattr(session, "just_confirmed_booking", False) or has_address:
            session.just_confirmed_booking = False
            slot_name = session.appointment_slot or ("શનિવારે સવારે 11:30 વાગ્યે" if lang == "gu" else ("शनिवार सुबह 11:30 बजे" if lang == "hi" else "Saturday at 11:30 AM"))
            is_avail, avail_reason = appointment_engine.validate_slot_availability(slot_name, getattr(session, "phone_number", None))
            is_tuesday = any(w in (slot_name or "").lower() for w in ["tuesday", "tue", "મંગળવાર", "મંગળવારે", "मंगलवार"])
            if not is_avail:
                session.appointment_status = "requested"
                session.appointment_slot = None
                if is_tuesday:
                    if lang == "gu":
                        return (
                            f"અમે ચોક્કસ આવવા માંગીએ છીએ {name_title}! પરંતુ મંગળવારે અમારા વર્કશોપમાં લાકડાની સીઝનિંગ અને મશીન મેન્ટેનન્સ રહે છે. 🪵⚙️\n\n"
                            f"શું અમે *બુધવારે* અથવા આ *શનિવારે સવારે 11:30 વાગ્યે* કે *રવિવારે સાંજે 4:00 વાગ્યે* તમારી ફ્રી લેઝર માપણી માટે આવીએ? 📐"
                        )
                    elif lang == "hi":
                        return (
                            f"हम ज़रूर आना चाहेंगे {name_title}! लेकिन मंगलवार को हमारे वर्कशॉप में लकड़ी की सीजनिंग और मशीनों का मेंटेनेंस रहता है। 🪵⚙️\n\n"
                            f"क्या हम *बुधवार* को या इस *शनिवार सुबह 11:30 बजे* अथवा *रविवार शाम 4:00 बजे* 15 मिनट की फ्री विज़िट तय कर लें? 📐"
                        )
                    return (
                        f"We would love to visit {name_title}! However, on Tuesdays our workshop is dedicated to timber seasoning and machinery maintenance. 🪵⚙️\n\n"
                        f"Could we schedule your free measurement visit on *Wednesday* or this *Saturday at 11:30 AM* / *Sunday at 4:00 PM* instead? 📐"
                    )
                else:
                    return avail_reason

            session.appointment_status = "confirmed"
            slot_name = session.appointment_slot or ("શનિવારે સવારે 11:30 વાગ્યે" if lang == "gu" else ("शनिवार सुबह 11:30 बजे" if lang == "hi" else "Saturday at 11:30 AM"))
            project_name = session.project_type or ("કસ્ટમ ફર્નિચર" if lang == "gu" else ("कस्टम फर्नीचर" if lang == "hi" else "custom woodwork"))
            addr_text = session.site_address or user_text.strip()
            if not any(n.startswith("address:") for n in session.notes):
                session.notes.append(f"address: {addr_text}")
            if lang == "gu":
                return (
                    f"બુકિંગ પાકું થઈ ગયું! 📅✨ અમે *{slot_name}* ના રોજ તમારા સરનામે (*{addr_text}*) તમારા *{project_name}* માટે પહોંચી જઈશું.\n\n"
                    f"અમારી ટીમ સાથે લેઝર મેઝરમેન્ટ ટેપ અને લાકડા/PU ફિનિશના અસલી સેમ્પલ્સ (સાગવાન, શીશમ, મરીન પ્લાય, PU પોલિશ swatches) લઈને આવશે. પહોંચવાના ૩૦ મિનિટ પહેલાં તમને ફોન કરીશું. મળવા માટે ઉત્સુક છીએ! 🙏🪵"
                )
            elif lang == "hi":
                return (
                    f"बुकिंग पक्की हो गई! 📅✨ हम *{slot_name}* को आपके पते (*{addr_text}*) पर *{project_name}* के लिए पहुँच जाएंगे।\n\n"
                    f"हमारी मास्टर कारिगर टीम साथ में लेज़र मेज़रमेंट टूल्स और लकड़ी/PU फिनिश के असली सैंपल्स (सागवान, शीशम, मरीन प्लाई, PU swatches) लेकर आएगी। आने से 30 मिनट पहले आपको फोन करेंगे। आपसे मिलने की प्रतीक्षा रहेगी! 🙏🪵"
                )
            return (
                f"Booking confirmed! 📅✨ We will visit you on *{slot_name}* at *{addr_text}* for your *{project_name}*.\n\n"
                f"Our master carpenter team will bring laser measurement tools and physical wood/PU finish samples (Teak, Sheesham, Marine Ply swatches). We will call you 30 minutes before arrival. Looking forward to meeting you! 🙏🪵"
            )

        # 4b. Customer asked for Final Price / Net Rate / Best Price (Return Final Price ONLY with zero questions, timeline, or visit pitches)
        is_final_price_inquiry = any(
            k in text_lower for k in [
                "final price", "final rate", "final cost", "final quote", "what your final price",
                "what is your final price", "whats your final price", "what is final price",
                "give final price", "tell final price", "what final price", "last price",
                "last rate", "lowest price", "bottom price", "rock bottom", "fixed price",
                "net price", "cheapest price", "minimum price", "kam se kam",
                "फाइनल प्राइस", "लास्ट प्राइस", "फाइनल रेट", "फाइनल भाव", "आखिरी रेट",
                "पक्का रेट", "अंतिम रेट", "अंतिम भाव", "फाइनल कितना", "लास्ट कितना",
                "ફાઇનલ ભાવ", "છેલ્લો ભાવ", "લાસ્ટ પ્રાઇસ", "ફાઇનલ કિંમત", "છેલ્લી કિંમત",
                "પાક્કો ભાવ", "છેલ્લે કેટલા"
            ]
        ) or any(
            phrase in text_lower for phrase in [
                "your final price", "the final price", "tell me final", "give me final",
                "bhav final", "rate final", "final bolo", "last bolo"
            ]
        )
        if is_final_price_inquiry:
            p_name = session.project_type or "Custom Furniture"
            dim_info = parse_dimension_details(session.dimensions, text_lower) if session.dimensions else {}
            quote = calculate_turnkey_quote(session.project_type, dim_info, lang) if (session.project_type and session.dimensions) else {}
            sqft = int(quote.get("sqft") or 0) if session.dimensions else 0
            dim_str = session.dimensions or ""
            p_lower = p_name.lower()

            # 1. Sofa
            if any(k in p_lower for k in ["sofa", "couch", "સોફા", "सोफा"]):
                if "3" in (session.dimensions or "") or "three" in (session.dimensions or "").lower():
                    if lang == "gu":
                        return (
                            f"અમારા *Custom Wooden Sofa (3-Seater)* માટે છેલ્લો અને પાક્કો વર્કશોપ ભાવ:\n\n"
                            f"• *3-સીટર સોલિડ વુડ સોફા*: *₹22,000 નેટ*\n\n"
                            f"*(સીઝન્ડ સાગ/શીશમ લાકડું, 40D હાઈ-ડેન્સિટી કુશન્સ, વોશેબલ ફેબ્રિક અને ડિલિવરી સહિત, કોઈ છુપો ખર્ચ નથી.)*"
                        )
                    elif lang == "hi":
                        return (
                            f"हमारे *Custom Wooden Sofa (3-Seater)* के लिए अंतिम और फाइनल वर्कशॉप रेट:\n\n"
                            f"• *3-सीटर सॉलिड वुड सोफा*: *₹22,000 नेट*\n\n"
                            f"*(सागवान/शीशम लकड़ी, 40D हाई-डेंसिटी कुशन, वॉशेबल फैब्रिक और डोरस्टेप डिलीवरी सहित, कोई छिपा हुआ खर्च नहीं है।)*"
                        )
                    return (
                        f"Our final workshop-direct price for *Custom Wooden Sofa (3-Seater)* is:\n\n"
                        f"• *3-Seater Solid Wood Sofa*: *₹22,000 net*\n\n"
                        f"*(Includes seasoned solid Teak/Sheesham timber, 40D high-density cushions, washable fabric covers, and doorstep delivery with zero hidden charges.)*"
                    )
                elif "5" in (session.dimensions or "") or "five" in (session.dimensions or "").lower():
                    if lang == "gu":
                        return (
                            f"અમારા *Custom Wooden Sofa (5-Seater 3+1+1)* માટે છેલ્લો અને પાક્કો વર્કશોપ ભાવ:\n\n"
                            f"• *5-સીટર સોફા સેટ (3+1+1)*: *₹35,000 નેટ*\n\n"
                            f"*(સોલિડ સીઝન્ડ લાકડું, 40D કુશન્સ અને ડિલિવરી સહિત, કોઈ છુપો ખર્ચ નથી.)*"
                        )
                    elif lang == "hi":
                        return (
                            f"हमारे *Custom Wooden Sofa (5-Seater 3+1+1)* के लिए अंतिम और फाइनल वर्कशॉप रेट:\n\n"
                            f"• *5-सीटर सोफा सेट (3+1+1)*: *₹35,000 नेट*\n\n"
                            f"*(सॉलिड सीजन्ड लकड़ी, 40D कुशन और डोरस्टेप डिलीवरी सहित, कोई अतिरिक्त चार्ज नहीं है।)*"
                        )
                    return (
                        f"Our final workshop-direct price for *Custom Wooden Sofa (5-Seater 3+1+1)* is:\n\n"
                        f"• *5-Seater Sofa Set (3+1+1)*: *₹35,000 net*\n\n"
                        f"*(Includes solid seasoned timber, 40D high-resilience cushions, washable fabric covers, and delivery with zero hidden charges.)*"
                    )
                else:
                    if lang == "gu":
                        return (
                            f"અમારા *Custom Wooden Sofa* માટે છેલ્લો અને પાક્કો વર્કશોપ ભાવ:\n\n"
                            f"• *3-સીટર*: *₹22,000 નેટ*\n\n"
                            f"• *5-સીટર (3+1+1)*: *₹35,000 નેટ*\n\n"
                            f"• *L-શેપ સેક્શનલ*: *₹48,000 નેટ*\n\n"
                            f"*(સોલિડ સાગ/શીશમ લાકડું, 40D કુશન્સ અને ડિલિવરી સહિત, કોઈ છુપો ખર્ચ નથી.)*"
                        )
                    elif lang == "hi":
                        return (
                            f"हमारे *Custom Wooden Sofa* के लिए अंतिम और फाइनल वर्कशॉप रेट:\n\n"
                            f"• *3-सीटर*: *₹22,000 नेट*\n\n"
                            f"• *5-सीटर (3+1+1)*: *₹35,000 नेट*\n\n"
                            f"• *L-शेप सेक्शनल*: *₹48,000 नेट*\n\n"
                            f"*(सागवान/शीशम लकड़ी, 40D कुशन और डोरस्टेप डिलीवरी सहित, कोई अतिरिक्त चार्ज नहीं है।)*"
                        )
                    return (
                        f"Our final workshop-direct price for *Custom Wooden Sofa* is:\n\n"
                        f"• *3-Seater*: *₹22,000 net*\n\n"
                        f"• *5-Seater (3+1+1)*: *₹35,000 net*\n\n"
                        f"• *L-Shape Sectional*: *₹48,000 net*\n\n"
                        f"*(Includes solid seasoned timber, 40D high-resilience foam, washable fabric covers, and delivery with zero hidden charges.)*"
                    )

            # 1b. Custom Wooden Chairs
            if any(k in p_lower for k in ["chair", "chairs", "ખુરશી", "કુર્સી", "कुर्सी"]):
                qty_val = 4
                if session.dimensions:
                    q_m = re.search(r"\b(\d+)\b", session.dimensions)
                    if q_m:
                        qty_val = int(q_m.group(1))
                total_sheesham = qty_val * 3200
                total_teak = qty_val * 4200
                qty_label_en = f" ({qty_val} chairs)" if qty_val > 1 else ""
                qty_label_hi = f" ({qty_val} कुर्सियां)" if qty_val > 1 else ""
                qty_label_gu = f" ({qty_val} ખુરશીઓ)" if qty_val > 1 else ""

                if lang == "gu":
                    return (
                        f"અમારી *Custom Wooden Chairs (લાકડાની ખુરશીઓ)*{qty_label_gu} માટે છેલ્લો અને પાક્કો વર્કશોપ ભાવ:\n\n"
                        f"• *સોલિડ શીશમ ડાઇનિંગ ખુરશી (40D કુશનિંગ)*: *₹3,200 પ્રતિ ખુરશી* → *₹{total_sheesham:,} નેટ*\n\n"
                        f"• *સીઝન કરેલ સાગવાન (CP Teak) ખુરશી (પ્રીમિયમ PU પોલિશ)*: *₹4,200 પ્રતિ ખુરશી* → *₹{total_teak:,} નેટ*\n\n"
                        f"*(100% સીઝન્ડ લાકડું, મજબૂત ચૂલ-સાંધા જોઈન્ટ્સ, 40D સ્લીપવેલ ફોમ, વોશેબલ ફેબ્રિક અને 4-કોટ PU ફિનિશ સહિત, કોઈ છુપો ચાર્જ નથી.)*"
                    )
                elif lang == "hi":
                    return (
                        f"हमारी *Custom Wooden Chairs (लकड़ी की कुर्सियों)*{qty_label_hi} के लिए अंतिम और फाइनल वर्कशॉप रेट:\n\n"
                        f"• *सॉलिड शीशम डाइनिंग चेयर (40D कुशन सीट)*: *₹3,200 प्रति कुर्सी* → *₹{total_sheesham:,} नेट*\n\n"
                        f"• *सीजन किया हुआ सीपी सागवान चेयर (प्रीमियम PU पॉलिश)*: *₹4,200 प्रति कुर्सी* → *₹{total_teak:,} नेट*\n\n"
                        f"*(100% सीजन की हुई लकड़ी, मजबूत चूल-कब्जा जोड़, 40D स्लीपवेल फोम, वॉशेबल फैब्रिक और 4-कोट PU फिनिश सब शामिल है, कोई अतिरिक्त चार्ज नहीं है।)*"
                    )
                return (
                    f"Our final workshop-direct price for *Custom Wooden Chairs*{qty_label_en} is:\n\n"
                    f"• *Solid Sheesham Dining Chair (with 40D cushioned seat)*: *₹3,200 per chair* → *₹{total_sheesham:,} net*\n\n"
                    f"• *Seasoned CP Teak Chair (with premium PU polish)*: *₹4,200 per chair* → *₹{total_teak:,} net*\n\n"
                    f"*(Handcrafted with 100% seasoned timber, authentic mortise & tenon joinery, 40D high-resilience foam, stain-resistant fabric, and 4-coat PU finish with zero hidden charges.)*"
                )

            # 2. Dining Table
            if any(k in p_lower for k in ["dining", "table", "ટેબલ", "मेज"]):
                if lang == "gu":
                    return (
                        f"અમારા *Solid Wood Dining Table* માટે છેલ્લો અને પાક્કો વર્કશોપ ભાવ:\n\n"
                        f"• *6-સીટર ડાઇનિંગ ટેબલ (આશરે 6x3 ફૂટ)*: *₹36,000 નેટ* (સોલિડ ટેબલ + ૬ કુશન ખુરશીઓ & PU ફિનિશ)\n\n"
                        f"• *8-સીટર ડાઇનિંગ ટેબલ (આશરે 8x3.5 ફૂટ)*: *₹52,000 નેટ* (સોલિડ ટેબલ + ૮ કુશન ખુરશીઓ)\n\n"
                        f"*(100% સીઝન્ડ સાગ/શીશમ લાકડું, મોર્ટાઈઝ જોઈનરી અને ડિલિવરી સહિત, કોઈ છુપો ચાર્જ નથી.)*"
                    )
                elif lang == "hi":
                    return (
                        f"हमारे *Solid Wood Dining Table* के लिए अंतिम और फाइनल वर्कशॉप रेट:\n\n"
                        f"• *6-सीटर डाइनिंग टेबल (लगभग 6x3 फीट)*: *₹36,000 नेट* (सॉलिड टेबल + ६ कुशन कुर्सियां और PU फिनिश)\n\n"
                        f"• *8-सीटर डाइनिंग टेबल (लगभग 8x3.5 फीट)*: *₹52,000 नेट* (सॉलिड टेबल + ८ कुशन कुर्सियां)\n\n"
                        f"*(100% सीजन्ड सागवान/शीशम लकड़ी, मजबूत जोड़ और डोरस्टेप डिलीवरी सहित, कोई अतिरिक्त चार्ज नहीं है।)*"
                    )
                return (
                    f"Our final workshop-direct price for *Solid Wood Dining Table* is:\n\n"
                    f"• *6-Seater Dining Table (approx 6ft x 3ft)*: *₹36,000 net* (Solid Teak/Sheesham table with 6 cushioned chairs & 4-coat PU finish)\n\n"
                    f"• *8-Seater Dining Table (approx 8ft x 3.5ft)*: *₹52,000 net* (Solid Teak/Sheesham with 8 cushioned chairs)\n\n"
                    f"*(Includes 100% seasoned timber, precision mortise & tenon joinery, and doorstep delivery with zero hidden charges.)*"
                )

            # 3. Custom Storage Bed
            if any(k in p_lower for k in ["bed", "palang", "પલંગ", "पलंग"]):
                if lang == "gu":
                    return (
                        f"અમારા *Custom Storage Bed* માટે છેલ્લો અને પાક્કો વર્કશોપ ભાવ:\n\n"
                        f"• *ક્વીન પ્લેટફોર્મ બેડ (આશરે 6.5x5 ફૂટ)*: *₹26,000 નેટ* (હાર્ડવુડ પ્લાય, 1mm લેમિનેટ અને ૨ સ્ટોરેજ ડ્રોઅર્સ)\n\n"
                        f"• *કિંગ હાઇડ્રોલિક બેડ (આશરે 6.5x6 ફૂટ)*: *₹42,000 નેટ* (IS 710 મરીન પ્લાય, હેવી હાઇડ્રોલિક પંપ અને કુશન હેડબોર્ડ)\n\n"
                        f"*(ડિલિવરી અને ઓન-સાઇટ ફિટિંગ સહિત, કોઈ છુપો ચાર્જ નથી.)*"
                    )
                elif lang == "hi":
                    return (
                        f"हमारे *Custom Storage Bed* के लिए अंतिम और फाइनल वर्कशॉप रेट:\n\n"
                        f"• *क्वीन प्लेटफॉर्म बेड (लगभग 6.5x5 फीट)*: *₹26,000 नेट* (हार्डवुड प्लाई, 1mm लैमिनेट और २ बॉटम ड्रॉअर्स)\n\n"
                        f"• *किंग हाइड्रोलिक बेड (लगभग 6.5x6 फीट)*: *₹42,000 नेट* (IS 710 मरीन प्लाई, हैवी हाइड्रोलिक पंप और कुशन हेडबोर्ड)\n\n"
                        f"*(डोरस्टेप डिलीवरी और असेंबली सहित, कोई अतिरिक्त चार्ज नहीं है।)*"
                    )
                return (
                    f"Our final workshop-direct price for *Custom Storage Bed* is:\n\n"
                    f"• *Queen Size Platform Bed (approx 6.5ft x 5ft)*: *₹26,000 net* (Hardwood ply with 1mm laminate & 2 bottom storage drawers)\n\n"
                    f"• *King Size Hydraulic Bed (approx 6.5ft x 6ft)*: *₹42,000 net* (IS 710 marine ply, heavy-duty hydraulic pump & cushioned headboard)\n\n"
                    f"*(All-inclusive with doorstep delivery and on-site assembly with zero hidden charges.)*"
                )

            # 4. Wooden Windows
            if any(k in p_lower for k in ["window", "windows", "khidki", "khidkhi", "બારી", "बारी", "खिड़की"]):
                if lang == "gu":
                    return (
                        f"અમારી *Custom Wooden Windows* માટે છેલ્લો અને પાક્કો વર્કશોપ ભાવ:\n\n"
                        f"• *સીઝન્ડ સીપી સાગવાન બારી*: *₹1,250 પ્રતિ ચોરસ ફૂટ* (વેધરપ્રૂફ ચોખટ, 5mm ટફન્ડ ગ્લાસ અને SS-304 મચ્છર જાળી શટર સહિત નેટ ભાવ).\n\n"
                        f"*(કોઈ છુપો ચાર્જ નથી.)*"
                    )
                elif lang == "hi":
                    return (
                        f"हमारी *Custom Wooden Windows* के लिए अंतिम और फाइनल वर्कशॉप रेट:\n\n"
                        f"• *सीजन्ड सीपी सागवान खिड़की*: *₹1,250 प्रति स्क्वायर फीट* (वेदरप्रूफ चौखट, 5mm टफन्ड ग्लास और SS-304 मच्छर जाली पल्ले सहित नेट रेट)।\n\n"
                        f"*(कोई अतिरिक्त चार्ज नहीं है।)*"
                    )
                return (
                    f"Our final workshop-direct price for *Custom Wooden Windows* is:\n\n"
                    f"• *Seasoned CP Teak (Sagwan) Window*: *₹1,250 per sq. ft.* (Net price including weather-proof frame, 5mm toughened glass, and SS-304 insect mesh shutter).\n\n"
                    f"*(Zero hidden charges.)*"
                )

            # 5. Cabinet / Wardrobe / Modular Kitchen / General Sheet-good Millwork
            if sqft > 0:
                tot_lam = sqft * 1320
                tot_pu = sqft * 1680
                dim_title = f" ({dim_str}, {sqft} ચોરસ ફૂટ)" if lang == "gu" else (f" ({dim_str}, {sqft} स्क्वायर फीट)" if lang == "hi" else f" ({dim_str}, {sqft} sq.ft.)")
                if lang == "gu":
                    return (
                        f"તમારી *{p_name}*{dim_title} નો અમારો છેલ્લો અને પાક્કો વર્કશોપ ભાવ:\n\n"
                        f"• *1mm એન્ટી-સ્ક્રેચ લેમિનેટ ફિનિશ*: *₹1,320/ચોરસ ફૂટ* → *₹{tot_lam:,} નેટ*\n\n"
                        f"• *પ્રીમિયમ 4-કોટ PU પોલિશ (ઇટાલિયન ફિનિશ)*: *₹1,680/ચોરસ ફૂટ* → *₹{tot_pu:,} નેટ*\n\n"
                        f"*(આમાં 18mm IS 710 BWP વોટરપ્રૂફ મરીન પ્લાય, હેટીચ જર્મન સોફ્ટ-ક્લોઝ ફિટિંગ્સ, કારીગરી, ટ્રાન્સપોર્ટ અને ફિટિંગ બધું જ સામેલ છે, કોઈ પણ છુપો ચાર્જ નથી.)*"
                    )
                elif lang == "hi":
                    return (
                        f"आपकी *{p_name}*{dim_title} के लिए हमारा अंतिम और फाइनल वर्कशॉप रेट:\n\n"
                        f"• *1mm एंटी-स्क्रैच लैमिनेट फिनिश*: *₹1,320/स्क्वायर फीट* → *₹{tot_lam:,} net*\n\n"
                        f"• *प्रीमियम 4-कोट PU पॉलिश (इटैलियन फिनिश)*: *₹1,680/स्क्वायर फीट* → *₹{tot_pu:,} net*\n\n"
                        f"*(इसमें 18mm IS 710 BWP वाटरप्रूफ मरीन प्लाई, हेटिच जर्मन सॉफ्ट-क्लोज़ फिटिंग्स, कुशल लेबर, ट्रांसपोर्ट और ऑन-साइट फिटिंग सब शामिल है, कोई अतिरिक्त चार्ज नहीं है।)*"
                    )
                return (
                    f"Our final workshop-direct price for your *{p_name}*{dim_title} is:\n\n"
                    f"• *1mm Anti-Scratch Laminate Finish*: *₹1,320/sq.ft* → *₹{tot_lam:,} net*\n\n"
                    f"• *Premium 4-Coat PU Polish (Italian Finish)*: *₹1,680/sq.ft* → *₹{tot_pu:,} net*\n\n"
                    f"*(Includes 18mm IS 710 BWP Waterproof Marine Ply, Hettich German soft-close fittings, skilled labour, transport, and complete fitting with zero hidden charges.)*"
                )
            else:
                if lang == "gu":
                    return (
                        f"અમારી *{p_name}* માટે છેલ્લો અને પાક્કો વર્કશોપ ભાવ:\n\n"
                        f"• *1mm એન્ટી-સ્ક્રેચ લેમિનેટ ફિનિશ*: *₹1,250 થી ₹1,350 પ્રતિ ચોરસ ફૂટ* (નેટ ફાઇનલ ભાવ)\n\n"
                        f"• *પ્રીમિયમ 4-કોટ PU પોલિશ (ઇટાલિયન ફિનિશ)*: *₹1,650 થી ₹1,750 પ્રતિ ચોરસ ફૂટ* (નેટ ફાઇનલ ભાવ)\n\n"
                        f"*(આ અમારો વર્કશોપ-ડાયરેક્ટ આખરી ભાવ છે જેમાં 18mm IS 710 મરીન પ્લાય, હેટીચ જર્મન ફિટિંગ્સ, મજૂરી અને સાઇટ ફિટિંગ બધું જ આવી ગયું, કોઈ છુપો ખર્ચ નથી.)*"
                    )
                elif lang == "hi":
                    return (
                        f"हमारी *{p_name}* के लिए अंतिम और फाइनल वर्कशॉप रेट:\n\n"
                        f"• *1mm एंटी-स्क्रैच लैमिनेट फिनिश*: *₹1,250 से ₹1,350 प्रति स्क्वायर फीट* (ऑल-इन्क्लूसिव नेट रेट)\n\n"
                        f"• *प्रीमियम 4-कोट PU पॉलिश (इटैलियन फिनिश)*: *₹1,650 से ₹1,750 प्रति स्क्वायर फीट* (ऑल-इन्क्लूसिव नेट रेट)\n\n"
                        f"*(यह हमारा सीधा वर्कशॉप का सबसे वाजिब रेट है जिसमें 18mm IS 710 मरीन प्लाई, हेटिच जर्मन फिटिंग्स, लेबर और फिटिंग सब शामिल है, कोई छिपा हुआ खर्च नहीं है।)*"
                    )
                return (
                    f"Our final workshop-direct price for *{p_name}* is:\n\n"
                    f"• *1mm Anti-Scratch Laminate Finish*: *₹1,250 – ₹1,350 per sq. ft.* (all-inclusive net price)\n\n"
                    f"• *Premium 4-Coat PU Polish (Italian Finish)*: *₹1,650 – ₹1,750 per sq. ft.* (all-inclusive net price)\n\n"
                    f"*(This is our absolute best workshop-direct rate including 18mm IS 710 BWP Marine Ply, Hettich German soft-close fittings, skilled joinery, transport, and on-site installation with zero hidden charges.)*"
                )

        # 3. Customer agreed to schedule a visit or affirmed visit offer ("Haa aa jaiye", "Sure", "Saturday 11:30", "sunday 1:00 PM")
        if (user_is_scheduling or user_is_affirming or has_affirming_phrase or is_slot_selection) and session.appointment_status != "confirmed":
            session.appointment_status = "requested"
            c_slot = parse_custom_slot_time(user_text, lang)
            if c_slot:
                session.appointment_slot = c_slot
            elif not session.appointment_slot:
                if any(w in text_lower for w in ["sunday", "રવિવાર", "रविवार", "4 pm", "સાંજે", "શામ"]):
                    session.appointment_slot = "રવિવારે સાંજે 4:00 વાગ્યે (Sunday 4:00 PM)" if lang == "gu" else ("रविवार शाम 4:00 बजे (Sunday 4:00 PM)" if lang == "hi" else "Sunday at 4:00 PM")
                else:
                    session.appointment_slot = "શનિવારે સવારે 11:30 વાગ્યે (Saturday 11:30 AM)" if lang == "gu" else ("शनिवार सुबह 11:30 बजे (Saturday 11:30 AM)" if lang == "hi" else "Saturday at 11:30 AM")

            slot_name = session.appointment_slot
            is_avail, avail_reason = appointment_engine.validate_slot_availability(slot_name, getattr(session, "phone_number", None))
            is_tuesday = any(w in (slot_name or "").lower() for w in ["tuesday", "tue", "મંગળવાર", "મંગળવારે", "मंगलवार"])
            if not is_avail:
                session.appointment_slot = None
                if is_tuesday:
                    if lang == "gu":
                        return (
                            f"અમે ચોક્કસ આવવા માંગીએ છીએ {name_title}! પરંતુ મંગળવારે અમારા વર્કશોપમાં લાકડાની સીઝનિંગ અને મશીન મેન્ટેનન્સ રહે છે. 🪵⚙️\n\n"
                            f"શું અમે *બુધવારે* અથવા આ *શનિવારે સવારે 11:30 વાગ્યે* કે *રવિવારે સાંજે 4:00 વાગ્યે* તમારી ફ્રી લેઝર માપણી માટે આવીએ? 📐"
                        )
                    elif lang == "hi":
                        return (
                            f"हम ज़रूर आना चाहेंगे {name_title}! लेकिन मंगलवार को हमारे वर्कशॉप में लकड़ी की सीजनिंग और मशीनों का मेंटेनेंस रहता है। 🪵⚙️\n\n"
                            f"क्या हम *बुधवार* को या इस *शनिवार सुबह 11:30 बजे* अथवा *रविवार शाम 4:00 बजे* 15 मिनट की फ्री विज़िट तय कर लें? 📐"
                        )
                    return (
                        f"We would love to visit {name_title}! However, on Tuesdays our workshop is dedicated to timber seasoning and machinery maintenance. 🪵⚙️\n\n"
                        f"Could we schedule your free measurement visit on *Wednesday* or this *Saturday at 11:30 AM* / *Sunday at 4:00 PM* instead? 📐"
                    )
                else:
                    return avail_reason

            project_context = f" ({session.project_type})" if session.project_type else ""

            alt_hint_en = ""
            alt_hint_hi = ""
            alt_hint_gu = ""
            if not c_slot:
                if "sunday" in (slot_name or "").lower():
                    alt_hint_en = "(If Saturday at 11:30 AM works better for you, just let us know!)\n\n"
                    alt_hint_hi = "(अगर शनिवार सुबह 11:30 बजे का समय ज्यादा सुविधाजनक हो तो वो भी बता सकते हैं।)\n\n"
                    alt_hint_gu = "(જો શનિવારે સવારે 11:30 વાગ્યાનો સમય વધુ અનુકૂળ હોય તો એ પણ જણાવી શકો છો.)\n\n"
                elif "saturday" in (slot_name or "").lower():
                    alt_hint_en = "(If Sunday at 4:00 PM works better for you, just let us know!)\n\n"
                    alt_hint_hi = "(अगर रविवार शाम 4:00 बजे का समय ज्यादा सुविधाजनक हो तो वो भी बता सकते हैं।)\n\n"
                    alt_hint_gu = "(જો રવિવારે સાંજે 4:00 વાગ્યાનો સમય વધુ અનુકૂળ હોય તો એ પણ જણાવી શકો છો.)\n\n"

            if lang == "gu":
                return (
                    f"બહુ સરસ! અમે આ *{slot_name}* નો સમય તમારા માટે નોંધી લીધો છે. 📅✨\n\n"
                    f"કૃપા કરીને તમારું પૂરું સરનામું (ફ્લેટ/મકાન નંબર, સોસાયટી/એપાર્ટમેન્ટ) અને નજીકનો લેન્ડમાર્ક જણાવી દેશો જેથી અમારી ટીમ સમયસર પહોંચી શકે. 📍\n\n"
                    f"{alt_hint_gu}"
                    f"અમારી માસ્ટર કારીગર ટીમ લેસર મેઝરમેન્ટ ટૂલ્સ અને લાકડા/PU ફિનિશના અસલી સેમ્પલ્સ સાથે લાવશે{project_context}! 📐🪵"
                )
            elif lang == "hi":
                return (
                    f"बहुत बढ़िया! हमने इस *{slot_name}* का समय आपके लिए नोट कर लिया है। 📅✨\n\n"
                    f"कृपया अपना पूरा पता (मकान/फ्लैट नंबर, सोसायटी/अपार्टमेंट) और नज़दीकी लैंडमार्क शेयर कर दीजिए ताकि हमारी टीम समय पर पहुँच सके। 📍\n\n"
                    f"{alt_hint_hi}"
                    f"हमारी मास्टर कारिगर टीम लेज़र मेज़रमेंट टूल्स और लकड़ी/PU फिनिश के असली सैंपल्स साथ लाएगी{project_context}! 📐🪵"
                )
            return (
                f"Wonderful! We have noted *{slot_name}* for your home visit. 📅✨\n\n"
                f"Please share your complete address (Flat/House No., Society/Apartment name) and nearest landmark so our team can arrive on time. 📍\n\n"
                f"{alt_hint_en}"
                f"Our master carpenter team will bring laser measurement tools and physical wood/PU finish swatches{project_context}! 📐🪵"
            )

        # Check if customer has a new carpentry / material / design inquiry (even after appointment requested or confirmed)
        has_carpentry_inquiry = bool(
            re.search(
                r"\b(?:bed|beds|palang|king|queen|hydraulic|cabinet|cabinets|cabinate|cabinates|wardrobe|cupboard|almirah|kabaat|sofa|sofas|chair|chairs|khurshi|kursi|table|mej|dining|kitchen|rasoi|door|doors|darwaza|window|windows|khidki|bari|mandir|temple|pooja|tv unit|bookshelf|ply|marine ply|teak|sheesham|sagwan|laminate|acrylic|pu polish|material|meatrial|matrial|metrial|meterial|wood|timber|finish|finishes|polish|veneer|sample|samples|swatch|swatches|design|designs|color|colour|બારી|દરવાજો|કબાટ|પલંગ|સોફા|ખુરશી|ટેબલ|રસોઈ|મંદિર|લાકડું|સાગવાન|મરીન|પ્લાય|લેમિનેટ|મટિરિયલ|દરવાજા|अलमारी|पलंग|सोफा|कुर्सी|मेज|डाइनिंग|रसोई|किचन|मंदिर|खिड़की|लकड़ी|सागवान|प्लाई|लैमिनेट|मटेरियल)\b",
                text_lower,
            )
        ) or any(
            q in text_lower for q in [
                "price", "cost", "rate", "bhav", "kitna", "ketla", "final price", "last price", "discount", "quote", "quotation",
                "which is better", "which is best", "which one is better", "which wood", "which ply", "which material",
                "બજેટ", "ખર્ચ", "ભાવ", "કિંમત", "કયું સારું", "કઈ લાકડું",
                "बजट", "खर्च", "भाव", "दाम", "कीमत", "कौन सा अच्छा", "कौनसा अच्छा", "कौन सी लकड़ी", "कौन सा बढ़िया"
            ]
        ) or is_cannot_send_photo(text_lower)

        # 3b. Follow-up reminder if appointment already requested but address pending (and not asking about new carpentry items)
        if session.appointment_status == "requested" and not has_address and not has_carpentry_inquiry:
            c_slot_req = parse_custom_slot_time(user_text, lang)
            if c_slot_req:
                session.appointment_slot = c_slot_req
            slot_name = session.appointment_slot or ("શનિવારે સવારે 11:30 વાગ્યે" if lang == "gu" else ("शनिवार सुबह 11:30 बजे" if lang == "hi" else "Saturday at 11:30 AM"))
            is_avail, avail_reason = appointment_engine.validate_slot_availability(slot_name, getattr(session, "phone_number", None))
            if not is_avail:
                session.appointment_slot = None
                if lang == "gu":
                    return (
                        f"અમે ચોક્કસ આવવા માંગીએ છીએ {name_title}! પરંતુ મંગળવારે અમારા વર્કશોપમાં લાકડાની સીઝનિંગ અને મશીન મેન્ટેનન્સ રહે છે. 🪵⚙️\n\n"
                        f"શું અમે *બુધવારે* અથવા આ *શનિવારે સવારે 11:30 વાગ્યે* કે *રવિવારે સાંજે 4:00 વાગ્યે* તમારી ફ્રી લેઝર માપણી માટે આવીએ? 📐"
                    )
                elif lang == "hi":
                    return (
                        f"हम ज़रूर आना चाहेंगे {name_title}! लेकिन मंगलवार को हमारे वर्कशॉप में लकड़ी की सीजनिंग और मशीनों का मेंटेनेंस रहता है। 🪵⚙️\n\n"
                        f"क्या हम *बुधवार* को या इस *शनिवार सुबह 11:30 बजे* अथवा *रविवार शाम 4:00 बजे* 15 मिनट की फ्री विज़िट तय कर लें? 📐"
                    )
                return (
                    f"We would love to visit {name_title}! However, on Tuesdays our workshop is dedicated to timber seasoning and machinery maintenance. 🪵⚙️\n\n"
                    f"Could we schedule your free measurement visit on *Wednesday* or this *Saturday at 11:30 AM* / *Sunday at 4:00 PM* instead? 📐"
                )
            if lang == "gu":
                return (
                    f"જી! અમે તમારી મુલાકાત માટે *{slot_name}* નો સમય ધ્યાનમાં લીધો છે. 📅✨\n\n"
                    f"કૃપા કરીને તમારું પૂરું સરનામું (ફ્લેટ/મકાન નંબર, સોસાયટી) અને નજીકનો લેન્ડમાર્ક જણાવી દેશો જેથી અમારી ટીમ સમયસર પહોંચી શકે! 📍"
                )
            elif lang == "hi":
                return (
                    f"जी! हमने आपकी विज़िट के लिए *{slot_name}* का समय ध्यान में रखा है। 📅✨\n\n"
                    f"कृपया अपना पूरा पता (मकान/फ्लैट नंबर, सोसायटी/अपार्टमेंट) और नज़दीकी लैंडमार्क शेयर कर दीजिए ताकि हमारी टीम समय पर पहुँच सके! 📍"
                )
            return (
                f"Understood! We have noted *{slot_name}* for your site visit. 📅✨\n\n"
                f"Please share your complete address (Flat/House No., Society/Apartment name) and nearest landmark so our team can arrive on time! 📍"
            )

        # 3c-1. Rescheduling a confirmed appointment when customer asks for a new time or slot
        c_slot_resched = parse_custom_slot_time(user_text, lang)
        if session.appointment_status == "confirmed" and c_slot_resched and not has_carpentry_inquiry:
            is_avail, avail_reason = appointment_engine.validate_slot_availability(c_slot_resched, getattr(session, "phone_number", None))
            is_tuesday = any(w in c_slot_resched.lower() for w in ["tuesday", "tue", "મંગળવાર", "મંગળવારે", "मंगलवार"])
            if not is_avail:
                if is_tuesday:
                    if lang == "gu":
                        return (
                            f"અમે ચોક્કસ સમય બદલવા માંગીએ છીએ {name_title}! પરંતુ મંગળવારે અમારા વર્કશોપમાં લાકડાની સીઝનિંગ અને મશીન મેન્ટેનન્સ રહે છે. 🪵⚙️\n\n"
                            f"શું અમે *બુધવારે* અથવા આ *શનિવારે સવારે 11:30 વાગ્યે* કે *રવિવારે સાંજે 4:00 વાગ્યે* મુલાકાત ગોઠવીએ? 📐"
                        )
                    elif lang == "hi":
                        return (
                            f"हम ज़रूर समय बदलना चाहेंगे {name_title}! लेकिन मंगलवार को वर्कशॉप में मशीनों का मेंटेनेंस रहता है। 🪵⚙️\n\n"
                            f"क्या हम *बुधवार* को या इस *शनिवार सुबह 11:30 बजे* अथवा *रविवार शाम 4:00 बजे* विज़िट रख लें? 📐"
                        )
                    return (
                        f"We would love to reschedule {name_title}! However, on Tuesdays our workshop is dedicated to timber seasoning and machinery maintenance. 🪵⚙️\n\n"
                        f"Could we schedule your visit on *Wednesday* or this *Saturday at 11:30 AM* / *Sunday at 4:00 PM* instead? 📐"
                    )
                else:
                    if lang == "gu":
                        return f"માફ કરશો {name_title}, *{c_slot_resched}* નો સ્લોટ પહેલેથી બુક થયેલો છે. શું આપણે બીજા કોઈ સમયે મળી શકીએ?"
                    elif lang == "hi":
                        return f"क्षमा करें {name_title}, *{c_slot_resched}* का स्लॉट पहले से बुक है। क्या हम किसी और समय विज़िट रख सकते हैं?"
                    return f"Sorry {name_title}, the slot *{c_slot_resched}* is already fully booked. Could we reschedule for another time?"

            # Slot is available! Reschedule visit
            session.appointment_slot = c_slot_resched
            if getattr(session, "phone_number", None):
                try:
                    appointment_engine.reschedule_visit(session.phone_number, c_slot_resched)
                except Exception as ex:
                    logger.warning(f"Error rescheduling appointment in engine: {ex}")

            addr_str = f" at *{session.site_address}*" if session.site_address else ""
            if lang == "gu":
                return (
                    f"તમારો વિઝિટનો સમય બદલાઈ ગયો છે, {name_title}! 📅✨ તમારી નવી મુલાકાત *{c_slot_resched}*{addr_str} માટે કન્ફર્મ થઈ ગઈ છે.\n\n"
                    f"અમારી ટીમ સમયસર પહોંચી જશે. મળીએ છીએ! 🪵📐"
                )
            elif lang == "hi":
                return (
                    f"आपकी विज़िट का समय अपडेट कर दिया गया है, {name_title}! 📅✨ आपकी नई विज़िट *{c_slot_resched}*{addr_str} के लिए पक्की कर दी गई है।\n\n"
                    f"हमारी टीम समय पर पहुंचेगी। मिलते हैं! 🪵📐"
                )
            return (
                f"Your site visit has been rescheduled, {name_title}! 📅✨ We have updated your appointment to *{c_slot_resched}*{addr_str}.\n\n"
                f"Our master carpenter team will arrive on time with laser measurement tools and material samples. Looking forward to meeting you! 🪵📐"
            )

        # 3c. Reassurance if appointment already confirmed (ONLY when customer is checking booking status, NOT asking about carpentry/materials)
        is_checking_visit_status = any(
            b in text_lower for b in [
                "confirmed", "status", "are you coming", "will you come", "timing", "reach", "arrival",
                "kab aao", "kab aaoge", "aane wale", "pukka", "pakka", "aavsho", "aavso", "kyare", "kyare aavsho",
                "કન્ફર્મ", "આવશો", "ક્યારે આવશો", "કન્ફર્મ છે", "पक्की है", "कब आओगे", "आ रहे हो"
            ]
        ) or words.issubset({"ok", "okay", "done", "fine", "alright", "theek", "theek hai", "thik", "saras", "barabar", "સારું", "બરાબર", "ठीक है", "पक्का"})
        if session.appointment_status == "confirmed" and not has_carpentry_inquiry and is_checking_visit_status:
            slot_name = session.appointment_slot or ("શનિવારે સવારે 11:30 વાગ્યે" if lang == "gu" else ("शनिवार सुबह 11:30 बजे" if lang == "hi" else "Saturday at 11:30 AM"))
            if lang == "gu":
                return (
                    f"જી ચોક્કસ! તમારી વિઝિટ *{slot_name}* માટે પહેલેથી જ કન્ફર્મ છે. 👍\n\n"
                    f"અમારી ટીમ પહોંચવાના 30 મિનિટ પહેલાં તમને ફોન કરશે. જો કોઈ ડિઝાઇન કે ફોટો હોય તો અહીં મોકલી શકો છો! 🪵✨"
                )
            elif lang == "hi":
                return (
                    f"जी बिल्कुल! आपकी विज़िट *{slot_name}* के लिए पहले से ही पक्की है। 👍\n\n"
                    f"हमारी टीम पहुंचने से 30 मिनट पहले आपको कॉल करेगी। अगर कोई डिज़ाइन या फोटो हो तो आप यहां भेज सकते हैं! 🪵✨"
                )
            return (
                f"Yes, certainly! Your visit is confirmed for *{slot_name}*. 👍\n\n"
                f"Our team will call you 30 minutes before arrival. Feel free to share any photos or design ideas here anytime! 🪵✨"
            )


        # 3b. Option Selection from Comparison Quote (e.g. '1', '2', '3', 'option 1', 'option 2', 'option 3', '6x4', '10x10')
        comp_opts = getattr(session, "comparison_options", None) or []
        if not comp_opts and session.dimensions and " or " in session.dimensions:
            comp_opts = parse_all_dimension_options(session.dimensions)

        current_msg_dims = parse_all_dimension_options(text_lower)
        if len(current_msg_dims) < 2 and comp_opts and len(comp_opts) >= 2:
            opt1 = comp_opts[0]
            opt2 = comp_opts[1]
            raw1 = opt1.get("raw", "").lower()
            raw2 = opt2.get("raw", "").lower()

            is_select_opt1 = (
                text_lower.strip() in [
                    "1", "[1]", "option 1", "opt 1", "choice 1", "select 1", "choose 1", "1st", "first", "first one",
                    "pehla", "pehli", "pehla wala", "पहला", "पहला विकल्प", "પહેલું", "પહેલો", "પહેલો વિકલ્પ",
                    "go with 1", "go with option 1", "select option 1", "choose option 1", "i choose 1", "take 1"
                ]
                or (raw1 and text_lower.strip() == raw1)
                or (raw1 and raw1 in text_lower and any(w in text_lower for w in ["choose", "select", "final", "lock", "take", "go with", "પસંદ", "चुनें", "चाहिए"]))
            )
            is_select_opt2 = (
                text_lower.strip() in [
                    "2", "[2]", "option 2", "opt 2", "choice 2", "select 2", "choose 2", "2nd", "second", "second one",
                    "dusra", "dusri", "dusra wala", "दूसरा", "दूसरा विकल्प", "બીજું", "બીજો", "બીજો વિકલ્પ",
                    "go with 2", "go with option 2", "select option 2", "choose option 2", "i choose 2", "take 2"
                ]
                or (raw2 and text_lower.strip() == raw2)
                or (raw2 and raw2 in text_lower and any(w in text_lower for w in ["choose", "select", "final", "lock", "take", "go with", "પસંદ", "चुनें", "चाहिए"]))
            )
            is_select_opt3 = (
                text_lower.strip() in [
                    "3", "[3]", "option 3", "opt 3", "choice 3", "select 3", "choose 3", "3rd", "third", "third one",
                    "teesra", "ત્રીજું", "तीसरा", "visit", "laser visit", "book visit", "measurement visit"
                ]
                or "option 3" in text_lower
                or "book visit" in text_lower
                or "laser measurement" in text_lower
            )

            if is_select_opt1:
                session.dimensions = opt1["raw"]
                session.lead_status = "SPECIFICATION_CONFIRMED"
                quote1 = calculate_turnkey_quote(session.project_type, opt1, lang)
                sq1 = int(quote1.get("sqft", opt1.get("sqft", 0)))
                p_name = session.project_type or "Custom Furniture"
                l1 = int(opt1.get("length") or 0)
                w1 = int(opt1.get("width") or 0)
                dim_desc_en = f"{opt1['raw']} ft ({l1} ft Height × {w1} ft Width with 2 ft internal depth)" if (l1 and w1) else f"{opt1['raw']}"
                dim_desc_hi = f"{opt1['raw']} फीट ({l1} फीट ऊंचाई × {w1} फीट चौड़ाई, 2 फीट गहराई)" if (l1 and w1) else f"{opt1['raw']}"
                dim_desc_gu = f"{opt1['raw']} ફૂટ ({l1} ફૂટ ઊંચાઈ × {w1} ફૂટ પહોળાઈ, 2 ફૂટ ઊંડાઈ)" if (l1 and w1) else f"{opt1['raw']}"

                tot1_lam = quote1.get("total_lam") or quote1.get("total", 0)
                tot1_pu = quote1.get("total_pu") or int(round(tot1_lam * 1.27))
                rate1_lam = quote1.get("rate_lam") or quote1.get("rate", 1380)
                rate1_pu = quote1.get("rate_pu") or 1750

                if lang == "gu":
                    return (
                        f"ઉત્તમ પસંદગી, {name_title}! અમે તમારા {p_name} માટે *વિકલ્પ 1: {opt1['raw']} ({sq1} ચોરસ ફૂટ)* નક્કી કરી લીધું છે. 🪵✨\n\n"
                        f"📏 *ચોક્કસ માપ અને સ્પેસિફિકેશન*:\n"
                        f"• માપ: {dim_desc_gu}\n"
                        f"• કારકસ: 18mm IS 710 વોટરપ્રૂફ મરીન પ્લાય (BWP બોઇલિંગ વોટરપ્રૂફ)\n"
                        f"• હાર્ડવેર: હેટીચ જર્મન સોફ્ટ-ક્લોઝ હિન્જીસ અને ટેલિસ્કોપિક ચેનલ્સ\n\n"
                        f"💰 *ટર્ન-કી અંદાજિત કિંમત*:\n"
                        f"• 1mm એન્ટી-સ્ક્રેચ લેમિનેટમાં: *₹{tot1_lam:,} નેટ* ({sq1} ચોરસ ફૂટ × ₹{rate1_lam}/ચોરસ ફૂટ)\n"
                        f"• પ્રીમિયમ 4-કોટ PU પોલિશમાં: *₹{tot1_pu:,} નેટ* ({sq1} ચોરસ ફૂટ × ₹{rate1_pu}/ચોરસ ફૂટ)\n\n"
                        f"આમાં મટિરિયલ, ફિટિંગ્સ, કારીગરી અને સાઇટ ફિટિંગ બધું આવી ગયું. વર્કશોપમાં {quote1['timeline']} લાગે છે.\n\n"
                        f"દીવાલનું લેવલ અને સાચું માપ લેવા તથા ફિનિશ સેમ્પલ્સ જોવા માટે શું અમે આ *શનિવારે સવારે 11:30 વાગ્યે* કે *રવિવારે સાંજે 4:00 વાગ્યે* 15 મિનિટની ફ્રી માપણી માટે આવીએ? 📐🪵"
                    )
                elif lang == "hi":
                    return (
                        f"शानदार चयन, {name_title}! हमने आपके {p_name} के लिए *विकल्प 1: {opt1['raw']} ({sq1} स्क्वायर फीट)* फाइनल कर लिया है। 🪵✨\n\n"
                        f"📏 *सटीक नाप और स्पेसिफिकेशन*:\n"
                        f"• नाप: {dim_desc_hi}\n"
                        f"• कारकस: 18mm IS 710 वाटरप्रूफ मरीन प्लाई (BWP 72-घंटे टेस्टेड)\n"
                        f"• हार्डवेयर: हेटिच जर्मन सॉफ्ट-क्लोज़ फिटिंग्स\n\n"
                        f"💰 *टर्न-की कोटेशन*:\n"
                        f"• 1mm एंटी-स्क्रैच लैमिनेट में: *₹{tot1_lam:,} नेट* ({sq1} sq.ft × ₹{rate1_lam}/स्क्वायर फीट)\n"
                        f"• प्रीमियम 4-कोट PU पॉलिश में: *₹{tot1_pu:,} नेट* ({sq1} sq.ft × ₹{rate1_pu}/स्क्वायर फीट)\n\n"
                        f"इसमें पूरा रॉ मटेरियल, फिटिंग्स, डिलीवरी और ऑन-साइट फिटिंग शामिल है। वर्कशॉप में {quote1['timeline']} लगते हैं।\n\n"
                        f"दीवार का सही नाप लेने और मटेरियल सैंपल देखने के लिए क्या हम इस *शनिवार सुबह 11:30 बजे* या *रविवार शाम 4:00 बजे* 15 मिनट की फ्री विज़िट रख लें? 📐🪵"
                    )
                return (
                    f"Excellent choice, {name_title}! We have locked in *Option 1: {opt1['raw']} ({sq1} sq.ft.)* for your {p_name}. 🪵✨\n\n"
                    f"📏 *Finalized Measurement & Specs*:\n"
                    f"• Dimensions: {dim_desc_en}\n"
                    f"• Carcass: Calibrated 18mm IS 710 boiling-water-proof (BWP) marine ply\n"
                    f"• Hardware: Hettich German soft-close hinges & channels\n\n"
                    f"💰 *Turnkey Pricing*:\n"
                    f"• In 1mm anti-scratch laminate: *₹{tot1_lam:,} net* ({sq1} sq.ft × ₹{rate1_lam}/sq.ft)\n"
                    f"• In premium 4-coat Italian PU polish: *₹{tot1_pu:,} net* ({sq1} sq.ft × ₹{rate1_pu}/sq.ft)\n\n"
                    f"This is turn-key all-inclusive of raw materials, German hardware, workshop carpentry, transport, and complete site fitting. Workshop completion takes {quote1['timeline']}.\n\n"
                    f"Shall we arrange a free 15-minute measurement visit this *Saturday at 11:30 AM* or *Sunday at 4:00 PM* so our master craftsman can inspect wall levels and bring physical finish swatches? 📐🪵"
                )

            if is_select_opt2:
                session.dimensions = opt2["raw"]
                session.lead_status = "SPECIFICATION_CONFIRMED"
                quote2 = calculate_turnkey_quote(session.project_type, opt2, lang)
                sq2 = int(quote2.get("sqft", opt2.get("sqft", 0)))
                p_name = session.project_type or "Custom Furniture"
                tot2_lam = quote2.get("total_lam") or quote2.get("total", 0)
                tot2_pu = quote2.get("total_pu") or int(round(tot2_lam * 1.27))
                rate2_lam = quote2.get("rate_lam") or quote2.get("rate", 1380)
                rate2_pu = quote2.get("rate_pu") or 1750
                l2 = int(opt2.get("length") or 0)
                w2 = int(opt2.get("width") or 0)
                dim_desc_en = f"{opt2['raw']} ft ({l2} ft Height × {w2} ft Width with 2 ft internal depth)" if (l2 and w2) else f"{opt2['raw']}"
                dim_desc_hi = f"{opt2['raw']} फीट ({l2} फीट ऊंचाई × {w2} फीट चौड़ाई, 2 फीट गहराई)" if (l2 and w2) else f"{opt2['raw']}"
                dim_desc_gu = f"{opt2['raw']} ફૂટ ({l2} ફૂટ ઊંચાઈ × {w2} ફૂટ પહોળાઈ, 2 ફૂટ ઊંડાઈ)" if (l2 and w2) else f"{opt2['raw']}"

                if lang == "gu":
                    return (
                        f"ઉત્તમ પસંદગી, {name_title}! અમે તમારા {p_name} માટે *વિકલ્પ 2: {opt2['raw']} ({sq2} ચોરસ ફૂટ)* નક્કી કરી લીધું છે. 🪵✨\n\n"
                        f"📏 *ચોક્કસ માપ અને સ્પેસિફિકેશન*:\n"
                        f"• માપ: {dim_desc_gu}\n"
                        f"• કારકસ: 18mm IS 710 વોટરપ્રૂફ મરીન પ્લાય (BWP બોઇલિંગ વોટરપ્રૂફ)\n"
                        f"• હાર્ડવેર: હેટીચ જર્મન સોફ્ટ-ક્લોઝ હિન્જીસ અને ટેલિસ્કોપિક ચેનલ્સ\n\n"
                        f"💰 *ટર્ન-કી અંદાજિત કિંમત*:\n"
                        f"• 1mm એન્ટી-સ્ક્રેચ લેમિનેટમાં: *₹{tot2_lam:,} નેટ* ({sq2} ચોરસ ફૂટ × ₹{rate2_lam}/ચોરસ ફૂટ)\n"
                        f"• પ્રીમિયમ 4-કોટ PU પોલિશમાં: *₹{tot2_pu:,} નેટ* ({sq2} ચોરસ ફૂટ × ₹{rate2_pu}/ચોરસ ફૂટ)\n\n"
                        f"આમાં મટિરિયલ, ફિટિંગ્સ, કારીગરી અને સાઇટ ફિટિંગ બધું આવી ગયું. વર્કશોપમાં {quote2['timeline']} લાગે છે.\n\n"
                        f"દીવાલનું લેવલ અને સાચું માપ લેવા તથા ફિનિશ સેમ્પલ્સ જોવા માટે શું અમે આ *શનિવારે સવારે 11:30 વાગ્યે* કે *રવિવારે સાંજે 4:00 વાગ્યે* 15 મિનિટની ફ્રી માપણી માટે આવીએ? 📐🪵"
                    )
                elif lang == "hi":
                    return (
                        f"शानदार चयन, {name_title}! हमने आपके {p_name} के लिए *विकल्प 2: {opt2['raw']} ({sq2} स्क्वायर फीट)* फाइनल कर लिया है। 🪵✨\n\n"
                        f"📏 *सटीक नाप और स्पेसिफिकेशन*:\n"
                        f"• नाप: {dim_desc_hi}\n"
                        f"• कारकस: 18mm IS 710 वाटरप्रूफ मरीन प्लाई (BWP 72-घंटे टेस्टेड)\n"
                        f"• हार्डवेयर: हेटिच जर्मन सॉफ्ट-क्लोज़ फिटिंग्स\n\n"
                        f"💰 *टर्न-की कोटेशन*:\n"
                        f"• 1mm एंटी-स्क्रैच लैमिनेट में: *₹{tot2_lam:,} नेट* ({sq2} sq.ft × ₹{rate2_lam}/स्क्वायर फीट)\n"
                        f"• प्रीमियम 4-कोट PU पॉलिश में: *₹{tot2_pu:,} नेट* ({sq2} sq.ft × ₹{rate2_pu}/स्क्वायर फीट)\n\n"
                        f"इसमें पूरा रॉ मटेरियल, फिटिंग्स, डिलीवरी और ऑन-साइट फिटिंग शामिल है। वर्कशॉप में {quote2['timeline']} लगते हैं।\n\n"
                        f"दीवार का सही नाप लेने और मटेरियल सैंपल देखने के लिए क्या हम इस *शनिवार सुबह 11:30 बजे* या *रविवार शाम 4:00 बजे* 15 मिनट की फ्री विज़िट रख लें? 📐🪵"
                    )
                return (
                    f"Excellent choice, {name_title}! We have locked in *Option 2: {opt2['raw']} ({sq2} sq.ft.)* for your {p_name}. 🪵✨\n\n"
                    f"📏 *Finalized Measurement & Specs*:\n"
                    f"• Dimensions: {dim_desc_en}\n"
                    f"• Carcass: Calibrated 18mm IS 710 boiling-water-proof (BWP) marine ply\n"
                    f"• Hardware: Hettich German soft-close hinges & channels\n\n"
                    f"💰 *Turnkey Pricing*:\n"
                    f"• In 1mm anti-scratch laminate: *₹{tot2_lam:,} net* ({sq2} sq.ft × ₹{rate2_lam}/sq.ft)\n"
                    f"• In premium 4-coat Italian PU polish: *₹{tot2_pu:,} net* ({sq2} sq.ft × ₹{rate2_pu}/sq.ft)\n\n"
                    f"This is turn-key all-inclusive of raw materials, German hardware, workshop carpentry, transport, and complete site fitting. Workshop completion takes {quote2['timeline']}.\n\n"
                    f"Shall we arrange a free 15-minute measurement visit this *Saturday at 11:30 AM* or *Sunday at 4:00 PM* so our master craftsman can inspect wall levels and bring physical finish swatches? 📐🪵"
                )

            if is_select_opt3:
                session.appointment_status = "requested"
                session.lead_status = "SITE_VISIT_REQUESTED"
                if lang == "gu":
                    return (
                        f"ખૂબ સરસ, {name_title}! અમારા માસ્ટર કારીગર લેસર માપણી સાધનો સાથે તમારી સાઇટની રૂબરૂ મુલાકાત લેશે જેથી દીવાલનું લેવલ, સ્કીર્ટિંગ અને સ્વિચબોર્ડનું સાચું માપ મળી શકે. 📐🪵\n\n"
                        f"શું આપણે આ *શનિવારે સવારે 11:30 વાગ્યે* કે *રવિવારે સાંજે 4:00 વાગ્યે* 15 મિનિટની ફ્રી મુલાકાત ફિક્સ કરીએ?"
                    )
                elif lang == "hi":
                    return (
                        f"बहुत बढ़िया, {name_title}! हमारे मास्टर कारीगर लेज़र नाप टूल्स और मटेरियल सैंपल्स के साथ आपकी साइट का सटीक मुआयना करेंगे। 📐🪵\n\n"
                        f"क्या हम इस *शनिवार सुबह 11:30 बजे* या *रविवार शाम 4:00 बजे* 15 मिनट की फ्री विज़िट फाइनल कर लें?"
                    )
                return (
                    f"Wonderful, {name_title}! Our master craftsman will visit your site with laser measurement tools and physical material samples to measure your exact wall space, skirting, and switchboard clearances. 📐🪵\n\n"
                    f"Shall we lock in this *Saturday at 11:30 AM* or *Sunday at 4:00 PM* for your free 15-minute visit?"
                )

        # 3c. Unit Confirmation Handler (e.g. customer replies "feet", "ft", "in feet", "inches", "mm", "ha feet")
        unit_confirm_tokens = {
            "feet", "ft", "foot", "inch", "inches", "in", "mm", "meter", "meters", "m",
            "ફૂટ", "ફીટ", "फुट", "फीट"
        }
        is_unit_confirm = (
            bool(words.intersection(unit_confirm_tokens))
            or any(u in text_lower for u in ["in feet", "yes in feet", "ha feet", "haan feet", "yes feet", "it is feet", "feet me", "feet ma"])
        ) and len(words) <= 5 and bool(session.dimensions) and (" or " not in session.dimensions)

        if is_unit_confirm:
            session.unit_confirmed = True
            d_info = parse_dimension_details(session.dimensions, f"{session.dimensions} {text_lower}")
            l = int(d_info.get("length") or 10)
            w = int(d_info.get("width") or 10)
            u = d_info.get("unit") or "ft"
            sq = int(d_info.get("sqft") or (l * w))
            quote = calculate_turnkey_quote(session.project_type, d_info, lang)
            p_name = session.project_type or "Custom Furniture"
            tot_lam = quote.get("total_lam") or quote.get("total", 0)
            tot_pu = quote.get("total_pu") or int(round(tot_lam * 1.27))
            rate_lam = quote.get("rate_lam") or quote.get("rate", 1380)
            rate_pu = quote.get("rate_pu") or 1750

            if lang == "gu":
                return (
                    f"આભાર {name_title}! માપનું યુનિટ *ફૂટ (Feet)* કન્ફર્મ થઈ ગયું છે. 🪵✨\n\n"
                    f"📏 *કન્ફર્મ માપ અને ક્ષેત્રફળ*:\n"
                    f"• ઊંચાઈ (Height): {l} ફૂટ\n"
                    f"• પહોળાઈ (Width): {w} ફૂટ\n"
                    f"• યુનિટ: ફૂટ (Feet) *(કન્ફર્મ)*\n"
                    f"• ગણતરી કરેલ ક્ષેત્રફળ: {l} ફૂટ (ઊંચાઈ) × {w} ફૂટ (પહોળાઈ) = *{sq} ચોરસ ફૂટ* (પ્રમાણભૂત 2 ફૂટ ઊંડાઈ)\n\n"
                    f"💰 *ટર્ન-કી અંદાજિત કિંમત ({sq} ચોરસ ફૂટ માટે)*:\n"
                    f"• 1mm એન્ટી-સ્ક્રેચ લેમિનેટમાં: *₹{tot_lam:,} નેટ* ({sq} ચોરસ ફૂટ × ₹{rate_lam}/ચોરસ ફૂટ)\n"
                    f"• પ્રીમિયમ 4-કોટ PU પોલિશમાં: *₹{tot_pu:,} નેટ* ({sq} ચોરસ ફૂટ × ₹{rate_pu}/ચોરસ ફૂટ)\n\n"
                    f"આમાં મટિરિયલ, ફિટિંગ્સ, કારીગરી અને સાઇટ ફિટિંગ બધું આવી ગયું.\n\n"
                    f"દીવાલનું લેવલ અને સાચું માપ લેવા માટે શું અમે આ *શનિવારે સવારે 11:30 વાગ્યે* કે *રવિવારે સાંજે 4:00 વાગ્યે* ફ્રી માપણી માટે આવીએ? 📐🪵"
                )
            elif lang == "hi":
                return (
                    f"धन्यवाद {name_title}! नाप का यूनिट *फीट (Feet)* पुष्ट हो गया है। 🪵✨\n\n"
                    f"📏 *कन्फर्म नाप और क्षेत्रफल*:\n"
                    f"• ऊंचाई (Height): {l} ft\n"
                    f"• चौड़ाई (Width): {w} ft\n"
                    f"• यूनिट: Feet (ft) *(पुष्ट)*\n"
                    f"• निकाला गया क्षेत्रफल: {l} ft (Height) × {w} ft (Width) = *{sq} sq.ft.* (मानक 2 फीट गहराई)\n\n"
                    f"💰 *टर्न-की कोटेशन ({sq} sq.ft के लिए)*:\n"
                    f"• 1mm एंटी-स्क्रैच लैमिनेट में: *₹{tot_lam:,} नेट* ({sq} sq.ft × ₹{rate_lam}/स्क्वायर फीट)\n"
                    f"• प्रीमियम 4-कोट PU पॉलिश में: *₹{tot_pu:,} नेट* ({sq} sq.ft × ₹{rate_pu}/स्क्वायर फीट)\n\n"
                    f"इसमें पूरा रॉ मटेरियल, फिटिंग्स, डिलीवरी और ऑन-साइट फिटिंग शामिल है।\n\n"
                    f"दीवार का सही नाप लेने के लिए क्या हम इस *शनिवार सुबह 11:30 बजे* या *रविवार शाम 4:00 बजे* 15 मिनट की फ्री विज़िट रख लें? 📐🪵"
                )
            return (
                f"Thank you, {name_title}! We have confirmed the measurement unit as *Feet (ft)*. 🪵✨\n\n"
                f"📏 *Confirmed Measurements & Calculated Area*:\n"
                f"• Height: {l} ft\n"
                f"• Width: {w} ft\n"
                f"• Unit: Feet (ft) *(Confirmed)*\n"
                f"• Calculated Area: {l} ft (Height) × {w} ft (Width) = *{sq} sq.ft.* (Standard 2 ft internal depth)\n\n"
                f"💰 *Turnkey Quotation (Calculated for {sq} sq. ft)*:\n"
                f"• In 1mm anti-scratch laminate: *₹{tot_lam:,} net* ({sq} sq.ft × ₹{rate_lam}/sq.ft)\n"
                f"• In premium 4-coat Italian PU polish: *₹{tot_pu:,} net* ({sq} sq.ft × ₹{rate_pu}/sq.ft)\n\n"
                f"This is turn-key all-inclusive of 18mm IS 710 marine ply, Hettich German soft-close fittings, transport, and complete site fitting.\n\n"
                f"Shall we arrange a free 15-minute measurement visit this *Saturday at 11:30 AM* or *Sunday at 4:00 PM* so our master craftsman can inspect wall levels and bring physical finish swatches? 📐🪵"
            )

        # 4. Greetings & Initial Discovery
        greetings = {"hi", "hello", "hey", "namaste", "start", "greetings", "kemcho", "kem cho", "કેમ છો", "નમસ્તે", "પ્રણામ", "नमस्ते", "प्रणाम", "राधे राधे", "जय श्री कृष्णा"}
        has_greeting_word = bool(words.intersection(greetings)) or any(g in text_lower for g in ["kem cho", "કેમ છો", "નમસ્તે", "नमस्ते"])
        is_greeting = has_greeting_word and (
            len(words) <= 3 or (not session.project_type and not session.dimensions and not session.preferred_materials)
        )
        if is_greeting and len(session.history) <= 2:
            if lang == "gu":
                return (
                    f"નમસ્તે {name_title}! 🙏\n\n"
                    f"હું *રાજેશ શર્મા*, હેરિટેજ વુડવર્ક્સ (Heritage Woodworks) થી. "
                    f"અમે સાગવાન (Teak), શીશમ અને વોટરપ્રૂફ મરીન પ્લાયવુડમાંથી કબાટ/વોર્ડરોબ, મોડ્યુલર કિચન, સોફા સેટ, ડાઇનિંગ ટેબલ અને બારી-બારણા બનાવીએ છીએ.\n\n"
                    f"તમારે તમારા ઘર માટે શું બનાવવું છે? 🪵"
                )
            elif lang == "hi":
                return (
                    f"नमस्ते {name_title}! 🙏\n\n"
                    f"मैं *राजेश शर्मा*, हेरिटेज वुडवर्क्स (Heritage Woodworks) से। "
                    f"हम सागवान, शीशम और वाटरप्रूफ मरीन प्लाईवुड में कस्टमाइज्ड कबाट/वार्डरोब, मॉड्युलर किचन, लकड़ी के सोफा सेट, डाइनिंग टेबल और मेन डोर-खिड़कियां बनाते हैं।\n\n"
                    f"आप अपने घर के लिए क्या बनवाना चाहते हैं? 🪵"
                )
            return (
                f"Namaste {name_title}! 🙏\n\n"
                f"I am *Rajesh Sharma* from *Heritage Woodworks*. "
                f"We make custom wardrobes, modular kitchens, solid Teak/Sheesham sofas & dining sets, and architectural doors & windows.\n\n"
                f"What piece are you planning to make for your home? 🪵"
            )

        # Check if customer inquiry asks about Labour, Transport, or Total All-Inclusive Turnkey Cost
        is_labour_transport_inquiry = any(
            k in text_lower for k in [
                "labour", "labor", "transport", "transportation", "shipping", "delivery", "fitting charge",
                "total cost including", "including labour", "including transport", "labour and transport",
                "total cost", "all inclusive", "hidden charge",
                "લેબર", "ટ્રાન્સપોર્ટ", "ડિલિવરી", "મજૂરી", "ભાડું",
                "मजदूरी", "लेबर", "ट्रांसपोर्ट", "डिलीवरी", "भाड़ा"
            ]
        )
        if is_labour_transport_inquiry and (session.dimensions or session.project_type):
            dim_info = parse_dimension_details(session.dimensions, text_lower)
            quote = calculate_turnkey_quote(session.project_type, dim_info, lang)
            p_name = session.project_type or "Custom Woodwork"
            dim_str = session.dimensions or f"{int(quote.get('sqft', 80))} sq.ft."

            if quote.get("type") == "cabinet_wardrobe":
                b_lam = quote["breakdown_lam"]
                if lang == "gu":
                    return (
                        f"હા {name_title}! 🙏 અમારો ભાવ સંપૂર્ણ ટર્ન-કી (લેબર અને ટ્રાન્સપોર્ટ સહિત) નો હોય છે.\n\n"
                        f"તમારા *{p_name}* ({dim_str}, {int(quote['sqft'])} ચોરસ ફૂટ) નો સંપૂર્ણ હિસાબ:\n\n"
                        f"• *18mm IS 710 BWP મરીન પ્લાય*: ₹{b_lam['materials']:,}\n"
                        f"• *જર્મન સોફ્ટ-ક્લોઝ ફિટિંગ્સ (Hettich)*: ₹{b_lam['fittings']:,}\n"
                        f"• *1mm એન્ટી-સ્ક્રેચ લેમિનેટ ફિનિશ*: ₹{b_lam['finish']:,}\n"
                        f"• 🔨 *માસ્ટર કારીગરી & જોઈનરી લેબર*: *₹{b_lam['labour']:,}*\n"
                        f"• 🚚 *ઘર સુધી સેફ ટ્રાન્સપોર્ટ & ફિટિંગ*: *₹{b_lam['transport']:,}*\n"
                        f"━━━━━━━━━━━━━━━━━━━━\n"
                        f"• *કુલ ટર્ન-કી કિંમત (લેમિનેટ)*: *₹{quote['total_lam']:,}* (આશરે ₹{quote['rate_lam']}/ચોરસ ફૂટ)\n"
                        f"• *(અથવા પ્રીમિયમ 4-કોટ PU પોલિશમાં*: *₹{quote['total_pu']:,}* ઓલ-ઇન્ક્લુઝિવ)\n\n"
                        f"✅ *ઝીરો હિડન ચાર્જ*: સાઇટ પર કોઈ અલગથી મજૂરી કે ડિલિવરી ચાર્જ નથી લાગતો. બધું જ આમાં આવી ગયું!\n\n"
                        f"• *સમય*: {quote['timeline']} + 2 દિવસ ફિટિંગ.\n\n"
                        f"લેવલ અને સાઇઝ ચેક કરવા માટે શું અમે આ *શનિવારે સવારે 11:30 વાગ્યે* કે *રવિવારે સાંજે 4:00 વાગ્યે* ફ્રી માપણી મુલાકાત રાખીએ? 📐🪵"
                    )
                elif lang == "hi":
                    return (
                        f"जी हाँ {name_title}! 🙏 हमारा कोटेशन पूरी तरह से टर्न-की और ऑल-इन्क्लूसिव (लेबर और ट्रांसपोर्ट सहित) होता है।\n\n"
                        f"आपकी *{p_name}* ({dim_str}, {int(quote['sqft'])} स्क्वायर फीट) का पूरा हिसाब:\n\n"
                        f"• *18mm IS 710 BWP मरीन प्लाई*: ₹{b_lam['materials']:,}\n"
                        f"• *जर्मन सॉफ्ट-क्लोज़ फिटिंग्स (Hettich)*: ₹{b_lam['fittings']:,}\n"
                        f"• *1mm एंटी-स्क्रैच लैमिनेट फिनिश*: ₹{b_lam['finish']:,}\n"
                        f"• 🔨 *प्रिसिजन कारपेंट्री & वर्कशॉप लेबर*: *₹{b_lam['labour']:,}*\n"
                        f"• 🚚 *डोरस्टेप सेफ ट्रांसपोर्ट & ऑन-साइट फिटिंग*: *₹{b_lam['transport']:,}*\n"
                        f"━━━━━━━━━━━━━━━━━━━━\n"
                        f"• *कुल टर्न-की लागत (लैमिनेट)*: *₹{quote['total_lam']:,}* (लगभग ₹{quote['rate_lam']}/स्क्वायर फीट)\n"
                        f"• *(अथवा प्रीमियम 4-कोट PU पॉलिश में*: *₹{quote['total_pu']:,}* ऑल-इन्क्लूसिव)\n\n"
                        f"✅ *ज़ीरो हिडन चार्ज गारंटी*: इसमें पूरा मटेरियल, हार्डवेयर, लेबर और साइट पर इंस्टॉलेशन शामिल है। डिलीवरी पर कोई अतिरिक्त लेबर या किराया नहीं देना होगा!\n\n"
                        f"• *समय*: {quote['timeline']} + 2 दिन साइट फिटिंग।\n\n"
                        f"क्या हम इस *शनिवार सुबह 11:30 बजे* या *रविवार शाम 4:00 बजे* 15 मिनट की फ्री विज़िट तय कर लें? 📐🪵"
                    )
                return (
                    f"Yes {name_title}! 🙏 Our quotation is 100% turn-key and all-inclusive of labour, transport, and fitting.\n\n"
                    f"Here is the complete turn-key cost breakdown for your *{p_name}* ({dim_str}, {int(quote['sqft'])} sq.ft.):\n\n"
                    f"• *18mm IS 710 BWP Marine Plywood*: ₹{b_lam['materials']:,}\n"
                    f"• *German Soft-Close Hardware (Hettich)*: ₹{b_lam['fittings']:,}\n"
                    f"• *1mm Anti-Scratch Laminate Finish*: ₹{b_lam['finish']:,}\n"
                    f"• 🔨 *Precision Carpentry & Workshop Joinery Labour*: *₹{b_lam['labour']:,}*\n"
                    f"• 🚚 *Doorstep Safe Transport & On-site Fitting*: *₹{b_lam['transport']:,}*\n"
                    f"━━━━━━━━━━━━━━━━━━━━\n"
                    f"• *Total Turn-key Cost (Laminate)*: *₹{quote['total_lam']:,}* (around ₹{quote['rate_lam']}/sq.ft)\n"
                    f"• *(Or in Premium 4-Coat PU Polish*: *₹{quote['total_pu']:,}* all-inclusive)\n\n"
                    f"✅ *Zero Hidden Charges Guarantee*: This includes complete raw materials, hardware, workshop fabrication, transport, and on-site alignment. No extra labour or delivery fee is charged at site!\n\n"
                    f"• *Timeline*: {quote['timeline']} + 2 days installation.\n\n"
                    f"Shall we arrange a quick 15-minute measurement visit this *Saturday at 11:30 AM* or *Sunday at 4:00 PM* to verify site levels? 📐🪵"
                )
            else:
                tot = quote.get("total", 50000)
                b = quote.get("breakdown", {})
                labour_val = b.get("labour", int(tot * 0.18))
                transport_val = b.get("transport", int(tot * 0.05))
                if lang == "gu":
                    return (
                        f"હા {name_title}! 🙏 અમારો ભાવ ટર્ન-કી હોય છે, જેમાં મજૂરી અને ટ્રાન્સપોર્ટ બધું જ સામેલ છે:\n\n"
                        f"• *કામ*: *{p_name}* ({dim_str})\n"
                        f"• 🔨 *કારીગરી અને લેબર*: *₹{labour_val:,}*\n"
                        f"• 🚚 *ટ્રાન્સપોર્ટ અને ફિટિંગ*: *₹{transport_val:,}*\n"
                        f"• *કુલ કિંમત*: *₹{tot:,}* (ઓલ-ઇન્ક્લુઝિવ)\n\n"
                        f"સાઇટ પર કોઈ અલગ ખર્ચ નથી થતો. શું અમે રૂબરૂ માપણી માટે આવીએ? 📐"
                    )
                elif lang == "hi":
                    return (
                        f"जी हाँ {name_title}! 🙏 हमारा कोटेशन ऑल-इन्क्लूसिव होता है, जिसमें लेबर और ट्रांसपोर्ट सब शामिल है:\n\n"
                        f"• *प्रोजेक्ट*: *{p_name}* ({dim_str})\n"
                        f"• 🔨 *कारीगरी और लेबर*: *₹{labour_val:,}*\n"
                        f"• 🚚 *ट्रांसपोर्ट और फिटिंग*: *₹{transport_val:,}*\n"
                        f"• *कुल लागत*: *₹{tot:,}* (ऑल-इन्क्लूसिव)\n\n"
                        f"डिलीवरी पर कोई अलग चार्ज नहीं लगेगा। क्या हम नाप लेने के लिए विज़िट तय करें? 📐"
                    )
                return (
                    f"Yes {name_title}! 🙏 Our quotation is all-inclusive of labour, transport, and fitting:\n\n"
                    f"• *Project*: *{p_name}* ({dim_str})\n"
                    f"• 🔨 *Skilled Labour*: *₹{labour_val:,}*\n"
                    f"• 🚚 *Transport & On-site Assembly*: *₹{transport_val:,}*\n"
                    f"• *Total Turn-key Cost*: *₹{tot:,}* (all-inclusive)\n\n"
                    f"There are zero hidden costs on delivery. Shall we schedule a site measurement visit? 📐"
                )

        # Check if customer asks for an Exact / Instant Quote
        is_exact_quote_inquiry = any(
            k in text_lower for k in [
                "exact quote", "share me the exact quote", "share quote", "give quote", "instant quote",
                "quotation", "final quote", "pukka quote", "exact cost", "send quote",
                "कोटेशन", "पक्का कोटेशन", "पक्का भाव", "हिसाब", "ક્વોટેશન", "પાક્કો ભાવ"
            ]
        ) or (words == {"quote"} or words == {"rates"})
        if is_exact_quote_inquiry and (session.dimensions or session.project_type):
            dim_info = parse_dimension_details(session.dimensions, text_lower)
            quote = calculate_turnkey_quote(session.project_type, dim_info, lang)
            p_name = session.project_type or "Custom Cabinet"
            dim_str = session.dimensions or f"{int(quote.get('sqft', 80))} sq.ft."

            if quote.get("type") == "cabinet_wardrobe":
                if lang == "gu":
                    return (
                        f"અહીં તમારી *{p_name}* ({dim_str}, {int(quote['sqft'])} ચોરસ ફૂટ) નું સત્તાવાર ક્વોટેશન છે, {name_title}:\n\n"
                        f"📐 *માપ*: {int(quote['sqft'])} ચોરસ ફૂટ\n"
                        f"🪵 *મટિરિયલ*: 18mm IS 710 BWP વોટરપ્રૂફ મરીન પ્લાય (10 વર્ષની વોરંટી)\n"
                        f"⚙️ *હાર્ડવેર*: હેટીચ (Hettich) જર્મન સોફ્ટ-ક્લોઝ ફિટિંગ્સ\n\n"
                        f"📦 *ટર્ન-કી પેકેજ (લેબર & ટ્રાન્સપોર્ટ સહિત)*:\n"
                        f"1️⃣ *વિકલ્પ A — 1mm એન્ટી-સ્ક્રેચ લેમિનેટ ફિનિશ*:\n"
                        f"   • કુલ: *₹{quote['total_lam']:,}* (આશરે ₹{quote['rate_lam']}/ચોરસ ફૂટ)\n"
                        f"2️⃣ *વિકલ્પ B — પ્રીમિયમ 4-કોટ PU પોલિશ (ઇટાલિયન ફિનિશ)*:\n"
                        f"   • કુલ: *₹{quote['total_pu']:,}* (આશરે ₹{quote['rate_pu']}/ચોરસ ફૂટ)\n\n"
                        f"⏳ *બનાવવાનો સમય*: {quote['timeline']} + 2 દિવસ ફિટિંગ.\n"
                        f"🛡️ *વોરંટી*: લાકડા અને પ્લાયવુડ સ્ટ્રક્ચર પર 10 વર્ષની ગેરંટી.\n\n"
                        f"તમે કયું ફિનિશ પસંદ કરશો — *લેમિનેટ* કે *PU પોલિશ*? 🪵✨"
                    )
                elif lang == "hi":
                    return (
                        f"यह रहा आपकी *{p_name}* ({dim_str}, {int(quote['sqft'])} स्क्वायर फीट) का पक्का कोटेशन, {name_title}:\n\n"
                        f"📐 *क्षेत्रफल*: {int(quote['sqft'])} स्क्वायर फीट\n"
                        f"🪵 *कोर मटेरियल*: 18mm IS 710 BWP वाटरप्रूफ मरीन प्लाई (10 साल वारंटी)\n"
                        f"⚙️ *हार्डवेयर*: हेटिच (Hettich) जर्मन सॉफ्ट-क्लोज़ हिन्जेस और चैनल्स\n\n"
                        f"📦 *टर्न-की पैकेज (लेबर और ट्रांसपोर्ट सहित)*:\n"
                        f"1️⃣ *विकल्प A — 1mm एंटी-स्क्रैच लैमिनेट फिनिश*:\n"
                        f"   • कुल लागत: *₹{quote['total_lam']:,}* (लगभग ₹{quote['rate_lam']}/स्क्वायर फीट)\n"
                        f"2️⃣ *विकल्प B — प्रीमियम 4-कोट PU पॉलिश (इटैलियन फिनिश)*:\n"
                        f"   • कुल लागत: *₹{quote['total_pu']:,}* (लगभग ₹{quote['rate_pu']}/स्क्वायर फीट)\n\n"
                        f"⏳ *निर्माण समय*: {quote['timeline']} + 2 दिन ऑन-साइट इंस्टॉलेशन।\n"
                        f"🛡️ *वारंटी*: प्लाईवुड और फ्रेम पर 10 साल की मजबूती गारंटी।\n\n"
                        f"आप कौन सा फिनिश पसंद करेंगे — *लैमिनेट* या *PU पॉलिश*? 🪵✨"
                    )
                return (
                    f"Here is your official workshop quotation for *{p_name}* ({dim_str}, {int(quote['sqft'])} sq.ft.), {name_title}:\n\n"
                    f"📐 *Project Area*: {int(quote['sqft'])} sq. ft.\n"
                    f"🪵 *Core Material*: 18mm IS 710 Boiling Water Proof (BWP) Marine Ply (10-Year Warranty)\n"
                    f"⚙️ *Hardware*: German Soft-Close Hinges & Heavy-Duty Telescopic Channels (Hettich)\n\n"
                    f"📦 *Turn-key Packages (All-Inclusive of Labour & Transport)*:\n"
                    f"1️⃣ *Option A — 1mm Anti-Scratch Laminate (Merino/Century)*:\n"
                    f"   • Total: *₹{quote['total_lam']:,}* (around ₹{quote['rate_lam']}/sq.ft)\n"
                    f"   • Includes: Ply + German Fittings + Finish + Labour + Transport & Fitting.\n"
                    f"2️⃣ *Option B — Premium 4-Coat PU Polish (Italian Finish)*:\n"
                    f"   • Total: *₹{quote['total_pu']:,}* (around ₹{quote['rate_pu']}/sq.ft)\n"
                    f"   • Seamless, luxurious matte/satin showroom finish.\n\n"
                    f"⏳ *Completion Timeline*: {quote['timeline']}.\n"
                    f"🛡️ *Warranty*: 10 Years on core timber & plywood structure.\n\n"
                    f"Which finish would you prefer — *Laminate* or *PU Polish*? Or shall we book a quick visit to inspect the site? 📐✨"
                )

        # Check if customer selects a specific finish: Laminate, PU, Acrylic
        is_finish_selection = any(
            f in text_lower for f in [
                "laminate", "pu", "pu polish", "acrylic", "veneer",
                "લેમિનેટ", "પીયુ", "એક્રેલિક", "વિનિયર",
                "लैमिनेट", "पीयू", "एक्रेलिक", "विनीयर"
            ]
        ) and len(words) <= 4
        if is_finish_selection:
            dim_info = parse_dimension_details(session.dimensions, text_lower)
            quote = calculate_turnkey_quote(session.project_type, dim_info, lang)
            p_name = session.project_type or "Custom Furniture"
            dim_str = session.dimensions or f"{int(quote.get('sqft', 80))} sq.ft."

            if "pu" in text_lower or "પીયુ" in text_lower or "पीयू" in text_lower:
                pu_cost = quote.get("total_pu") or quote.get("total") or 150000
                if lang == "gu":
                    return (
                        f"ઉત્તમ પસંદગી, {name_title}! ✨ PU (Polyurethane) ઇટાલિયન પોલિશ તમારા *{p_name}* ({dim_str}) માટે સિલેક્ટ થઈ ગયું છે.\n\n"
                        f"• *કુલ ટર્ન-કી કિંમત*: *₹{pu_cost:,}* (18mm મરીન પ્લાય, હેટીચ ફિટિંગ્સ, 4-કોટ PU ફિનિશ, લેબર અને ટ્રાન્સપોર્ટ સહિત).\n"
                        f"• *બનાવવાનો સમય*: {quote['timeline']}.\n\n"
                        f"PU માં આપણે મેટ (Matte), સેટિન (Satin) કે હાઈ-ગ્લોસ (High-Gloss) લૂક રાખી શકીએ છીએ.\n\n"
                        f"શું અમે આ *શનિવારે સવારે 11:30 વાગ્યે* કે *રવિવારે સાંજે 4:00 વાગ્યે* અસલી PU સેમ્પલ્સ સાથે માપણી માટે આવીએ? 📐🪵"
                    )
                elif lang == "hi":
                    return (
                        f"शानदार पसंद, {name_title}! ✨ PU (Polyurethane) इटैलियन पॉलिश आपकी *{p_name}* ({dim_str}) के लिए तय हो गई है।\n\n"
                        f"• *कुल टर्न-की लागत*: *₹{pu_cost:,}* (18mm मरीन प्लाई, हेटिच फिटिंग्स, 4-कोट PU फिनिश, कुशल लेबर और ट्रांसपोर्ट सहित)।\n"
                        f"• *निर्माण समय*: {quote['timeline']}.\n\n"
                        f"PU में हम मैट (Matte), सैटिन (Satin) अथवा हाई-ग्लॉस (High-Gloss) बना सकते हैं।\n\n"
                        f"क्या हम इस *शनिवार सुबह 11:30 बजे* या *रविवार शाम 4:00 बजे* असली PU फिनिश सैंपल दिखाने आपके घर आएं? 📐🪵"
                    )
                return (
                    f"Excellent choice, {name_title}! ✨ PU (Polyurethane) Italian Polish is selected for your *{p_name}* ({dim_str}).\n\n"
                    f"• *Total Turn-key Cost*: *₹{pu_cost:,}* (Includes 18mm Marine Ply, Hettich German soft-close fittings, 4-coat PU finish, skilled polish labour, and transport/fitting).\n"
                    f"• *Timeline*: {quote['timeline']}.\n\n"
                    f"We can execute Matte, Satin, or High-Gloss PU. Shall we arrange a quick measurement visit this *Saturday at 11:30 AM* or *Sunday at 4:00 PM* to show you physical PU swatches? 📐🪵"
                )
            else:
                lam_cost = quote.get("total_lam") or quote.get("total") or 120000
                if lang == "gu":
                    return (
                        f"સમજી ગયો, {name_title}! 🪵 1mm એન્ટી-સ્ક્રેચ લેમિનેટ તમારા *{p_name}* ({dim_str}) માટે સિલેક્ટ થઈ ગયું છે.\n\n"
                        f"• *કુલ ટર્ન-કી કિંમત*: *₹{lam_cost:,}* (18mm IS 710 મરીન પ્લાય, હેટીચ ફિટિંગ્સ, લેમિનેટ, લેબર અને ટ્રાન્સપોર્ટ સહિત).\n"
                        f"• *બનાવવાનો સમય*: {quote['timeline']}.\n\n"
                        f"લેમિનેટમાં મેટ, સુએડ (Suede) અને ટેક્ષ્ચર વુડ ગ્રેઇન ઉપલબ્ધ છે.\n\n"
                        f"શું અમે લેમિનેટ કેટલોગ સાથે આ *શનિવારે સવારે 11:30 વાગ્યે* કે *રવિવારે સાંજે 4:00 વાગ્યે* માપણી મુલાકાત ગોઠવીએ? 📐✨"
                    )
                elif lang == "hi":
                    return (
                        f"समझ गया, {name_title}! 🪵 1mm एंटी-स्क्रैच लैमिनेट आपकी *{p_name}* ({dim_str}) के लिए तय हो गया है।\n\n"
                        f"• *कुल टर्न-की लागत*: *₹{lam_cost:,}* (18mm IS 710 मरीन प्लाई, हेटिच फिटिंग्स, 1mm लैमिनेट, लेबर और ट्रांसपोर्ट सहित)।\n"
                        f"• *निर्माण समय*: {quote['timeline']}.\n\n"
                        f"लैमिनेट में मैट, सुएड (Suede) और वुड-ग्रेन टेक्सचर के बहुत शानदार शेड्स उपलब्ध हैं।\n\n"
                        f"क्या हम शेड कैटलॉग के साथ इस *शनिवार सुबह 11:30 बजे* या *रविवार शाम 4:00 बजे* विज़िट तय करें? 📐✨"
                    )
                return (
                    f"Understood, {name_title}! 🪵 1mm Anti-Scratch Laminate (Merino / Century) is selected for your *{p_name}* ({dim_str}).\n\n"
                    f"• *Total Turn-key Cost*: *₹{lam_cost:,}* (Includes 18mm BWP Marine Ply, Hettich German soft-close fittings, 1mm laminate, skilled labour, and transport/fitting).\n"
                    f"• *Timeline*: {quote['timeline']}.\n\n"
                    f"We have great texture options: Matte, Suede, and Wood-Grain solid patterns.\n\n"
                    f"Would you like us to bring physical laminate shade cards to your site this *Saturday at 11:30 AM* or *Sunday at 4:00 PM*? 📐✨"
                )

        # 5. Customer states a Budget or requests Bargaining / Discount / Negotiation in current turn
        has_new_budget_number = bool(
            re.search(r"(?:budget\s*(?:is|of|around)?|have|max|for|in|only|બજેટ|ખર્ચ|बजट)\s*[:=]?\s*(?:rs\.?|inr|₹)?\s*(\d{1,3}(?:,\d{3})+|\d+)", text_lower)
            or re.search(r"\b(\d{1,3})\s*k\b", text_lower)
        )
        has_bargaining_words = bool(
            any(w in words for w in [
                "budget", "discount", "expensive", "costly", "cheaper", "reduce", "less", "concession", "afford",
                "બજેટ", "ઓછું", "ઓછા", "બજેટમાં", "ઓછો", "બજેટની",
                "बजट", "कम", "कम करो", "डिस्काउंट", "रियायत", "गुंजाइश", "कमती"
            ])
            or any(k in text_lower for k in [
                "too high", "too much", "can you do", "my budget", "within", "max",
                "ભાવ ઓછો", "ભાવ ઘટાડો", "ભાવ ઓછો કરો", "ભાવમાં કંઈક કરો",
                "भाव कम", "कुछ कम करो", "कम हो सकता", "कम करिए", "कम करो", "ज्यादा है", "बहुत महंगा"
            ])
        )
        is_current_bargaining_intent = (has_new_budget_number or has_bargaining_words) and not (
            user_is_affirming or bool(words.intersection(affirmative_words)) or has_affirming_phrase
        )
        if is_current_bargaining_intent and not (session.project_type and " & " in session.project_type):
            return generate_bargaining_response(session, session.customer_budget, user_text)

        # 5d. Master Carpenter Consultative Guidance & Education (Materials, Comparisons, Measurements)
        # 7a. Consultative Guidance: Plywood vs MDF
        is_ply_vs_mdf = any(
            k in text_lower for k in [
                "plywood or mdf", "mdf or plywood", "ply vs mdf", "mdf vs ply",
                "plywood vs mdf", "mdf or ply", "ply or mdf",
                "પ્લાય કે mdf", "પ્લાયવુડ કે mdf", "પ્લાય કે એમડીએફ",
                "प्लाई या mdf", "प्लाईवुड या mdf", "प्लाई या एमडीएफ"
            ]
        )
        if is_ply_vs_mdf:
            return compare_materials("bwp_marine_plywood", "mdf", lang)

        # 7b. Consultative Guidance: Which wood or material is best / good (supports typos like meatrial, matrial)
        is_which_wood = any(
            k in text_lower for k in [
                "which wood", "best wood", "good wood", "wood is good", "wood is best", "wood to choose",
                "which material", "best material", "good material", "material is best", "material is good",
                "which meatrial", "best meatrial", "good meatrial", "meatrial is best", "meatrial is good",
                "which matrial", "best matrial", "good matrial", "matrial is best", "matrial is good",
                "which metrial", "best metrial", "good metrial", "metrial is best", "metrial is good",
                "suggest material", "recommend material", "what material", "what meatrial",
                "કયું લાકડું સારું", "ક્યું લાકડું", "કયું લાકડું", "કોઈ લાકડું", "કોઈ લાકડુ", "સારી લાકડી", "સારું લાકડું",
                "કયું મટિરિયલ", "ક્યું મટીરીયલ", "સારું મટિરિયલ", "મટિરિયલ સારું",
                "कौन सी लकड़ी", "कौनसी लकड़ी", "लकड़ी अच्छी", "लकड़ी बढ़िया", "लकड़ी कौन सी", "which ply", "konsi ply", "konsa wood",
                "कौन सा मटेरियल", "कौनसा मटेरियल", "मटेरियल अच्छा", "मटेरियल बढ़िया", "कौन सा माल"
            ]
        ) and not is_final_price_inquiry
        if not is_which_wood and any(m in text_lower for m in ["material", "meatrial", "matrial", "metrial", "meterial", "wood", "ply", "લાકડું", "મટિરિયલ", "लकड़ी", "मटेरियल"]):
            if any(w in text_lower for w in ["which", "what", "best", "good", "better", "suggest", "recommend", "કયું", "સારું", "કઈ", "कौन", "अच्छा", "बढ़िया"]):
                is_which_wood = True

        if is_which_wood:
            conf_reminder_en = f"\n\n*(And during our visit on *{session.appointment_slot}*, our team will bring physical wood swatches and laminate samples so you can touch and compare them in person! 🪵📐)*" if session.appointment_status == "confirmed" else "\n\nWhich room or furniture piece are you planning right now? 😊"
            conf_reminder_hi = f"\n\n*(और इस *{session.appointment_slot}* की विज़िट में हमारी टीम सागवान, शीशम, मरीन प्लाई और लैमिनेट के असली सैंपल्स साथ लाएगी ताकि आप खुद देखकर पसंद कर सकें! 🪵📐)*" if session.appointment_status == "confirmed" else "\n\nआप किस कमरे के लिए क्या बनवाना चाहते हैं? 😊"
            conf_reminder_gu = f"\n\n*(અને આ *{session.appointment_slot}* ની મુલાકાતમાં અમારી ટીમ સાગ, શીશમ, મરીન પ્લાય અને લેમિનેટના અસલી સેમ્પલ્સ તમારી સાઇટ પર સાથે જ લાવશે જેથી તમે રૂબરૂ જોઈ શકો! 🪵📐)*" if session.appointment_status == "confirmed" else "\n\nતમે કયા રૂમ માટે અને શું બનાવવા માંગો છો? 😊"

            if lang == "gu":
                return (
                    "ઉત્તમ સવાલ! લાકડા અને મટિરિયલની સાચી પસંદગી તમારી જગ્યા અને ઉપયોગ પર આધાર રાખે છે: 🪵\n\n"
                    "1. *સોલિડ સાગવાન (CP Teak)*: કુદરતી તેલથી ભરપૂર, ઊધઈ સામે અત્યંત મજબૂત કુદરતી પ્રતિકાર, આજીવન ચાલતા મેઈન દરવાજા, પૂજા મંદિર અને હેરિટેજ ફર્નિચર માટે શ્રેષ્ઠ.\n"
                    "2. *સોલિડ શીશમ (Rosewood)*: ખૂબ વજનદાર અને મજબૂત, ડાર્ક-લાઈટ રેસા વાળું, સોફા અને ડાઇનિંગ ટેબલ માટે ઉત્તમ.\n"
                    "3. *IS 710 BWP મરીન પ્લાય + 1mm લેમિનેટ*: 72 કલાક ઉકળતા પાણીમાં પણ ન બગડે તેવી બોઈલિંગ વોટરપ્રૂફ શક્તિ, ક્યારેય વળતું નથી, મોડ્યુલર કિચન અને બેડરૂમ કબાટ માટે સૌથી સરળ મેન્ટેનન્સ વાળો વિકલ્પ!"
                    f"{conf_reminder_gu}"
                )
            elif lang == "hi":
                return (
                    "बहुत ही सही सवाल! लकड़ी और मटेरियल का सही चुनाव इस बात पर निर्भर करता है कि आप इसे किस कमरे और किस काम के लिए बनवा रहे हैं: 🪵\n\n"
                    "1. *सॉलिड सागवान (CP Teak)*: अपने प्राकृतिक तेलों के कारण दीमक के प्रति अत्यधिक प्राकृतिक प्रतिरोधी, मुख्य दरवाजों, पूजा मंदिर और पीढ़ियों तक चलने वाले फर्नीचर के लिए सबसे उत्तम।\n"
                    "2. *सॉलिड शीशम*: बहुत मजबूत और भारी लकड़ी जिसमें सुंदर प्राकृतिक धारियां होती हैं। सोफा सेट, डाइनिंग टेबल और बेड के लिए बेहतरीन।\n"
                    "3. *IS 710 BWP मरीन प्लाई + 1mm लैमिनेट*: 72 घंटे उबलते पानी में भी खराब न होने वाली ताकत, मॉड्युलर किचन और बेडरूम अलमारी के लिए सबसे टिकाऊ और कम देखरेख वाला विकल्प!"
                    f"{conf_reminder_hi}"
                )
            return (
                "Excellent question! Choosing the right wood and material depends on the room and how heavily it will be used: 🪵\n\n"
                "1. *Solid Teak Wood (CP Sagwan)*: Naturally rich in protective oils, exceptionally termite-resistant, ideal for main doors, sacred mandirs, and heirloom dining sets.\n"
                "2. *Solid Sheesham (Indian Rosewood)*: Very dense, heavy timber with distinguished high-contrast grain. Perfect for sturdy 3-seater sofas and heavy bed frames.\n"
                "3. *IS 710 BWP Marine Plywood + 1mm Laminate*: 72-hour boiling water proof, zero warping, making it the most practical, zero-hassle choice for modular kitchens and bedroom wardrobes."
                f"{conf_reminder_en}"
            )

        # 7b2. Consultative Guidance: Customer asks How to measure (kitchen, wardrobe, space)
        is_how_to_measure = any(
            k in text_lower for k in [
                "how can i measure", "how to measure", "how do i measure", "how can we measure",
                "how to take measurement", "how to take measurements", "how to measure kitchen",
                "how to measure wardrobe", "measurement guide", "measuring guide", "how to take dimensions",
                "how to calculate size", "guide to measure", "how to measure size", "take measurement",
                "માપ કેવી રીતે લેવું", "નાપ કેવી રીતે લેવું", "કેવી રીતે માપ લેવાય", "કેવી રીતે નાપ લેવું", "માપ કેમ લેવું",
                "નાપ કેમ લેવાય", "માપ કઈ રીતે લેવું",
                "नाप कैसे लें", "नाप कैसे लेते हैं", "मेजरमेंट कैसे करें", "नाप कैसे नापें", "किचन का नाप कैसे लें",
                "नाप कैसे लिया जाता है", "नाप कैसे निकालें"
            ]
        )
        if is_how_to_measure:
            return get_measurement_guide(session.project_type, lang)

        # 7c. Consultative Guidance: Customer does not know measurements
        is_no_dimensions = any(
            k in text_lower for k in [
                "don't know measurement", "dont know measurement", "no measurement", "don't know size",
                "dont know size", "no idea of size", "no idea about size", "not sure about size",
                "don't have size", "dont have size", "no measurements", "don't know measurements", "dont know measurements",
                "માપ નથી ખબર", "સાઇઝ નથી ખબર", "માપ ખબર નથી", "નાપ નથી ખબર", "સાંઈઝ ખબર નથી", "નાપ નથી",
                "નાપનું ધ્યાન નથી", "નાપ નથી જાણતો", "નાપ નથી જાણતી",
                "नाप नहीं पता", "साइज़ नहीं पता", "नाप का अंदाज़ा नहीं", "नाप नहीं है", "साइज नहीं मालूम", "नाप का पता नहीं", "माप नथी"
            ]
        )
        if is_no_dimensions:
            if lang == "gu":
                return (
                    f"બિલકુલ ચિંતા કરશો નહીં {name_title}! માપની ચિંતા તમારે કરવાની જરૂર નથી. 📏\n\n"
                    f"સામાન્ય સ્ટાન્ડર્ડ માપનો ખ્યાલ:\n"
                    f"• કબાટ/વોર્ડરોબ: ૭ ફૂટ ઊંચાઈ અને ૪ થી ૮ ફૂટ પહોળાઈ (આશરે ૨૮ થી ૫૬ ચોરસ ફૂટ)\n"
                    f"• પલંગ: ક્વીન સાઇઝ (૫ x ૬.૫ ફૂટ) અને કિંગ સાઇઝ (૬ x ૬.૫ ફૂટ)\n"
                    f"• સોફા: ૩-સીટર આશરે ૬.૫ ફૂટ, ૫-સીટર (3+1+1) આશરે ૧૦-૧૨ ફૂટ\n\n"
                    f"સૌથી શ્રેષ્ઠ બાબત એ છે કે અમારી માસ્ટર કારીગર ટીમ અમદાવાદમાં તમારા ઘરે આવીને *૧૦૦% ફ્રી લેઝર માપણી* કરી આપશે અને સાથે સાગવાન/મરીન પ્લાય તથા ફિનિશના અસલી સેમ્પલ્સ પણ બતાવશે! 📐🪵\n\n"
                    f"શું અમે આ *શનિવારે સવારે ૧૧:૩૦ વાગ્યે* કે *રવિવારે સાંજે ૪:૦૦ વાગ્યે* ફ્રી માપણી મુલાકાત ગોઠવીએ? 😊"
                )
            elif lang == "hi":
                return (
                    f"बिल्कुल चिंता मत कीजिए {name_title}! नाप की चिंता आपको करने की ज़रूरत नहीं है। 📏\n\n"
                    f"आमतौर पर स्टैंडर्ड नाप:\n"
                    f"• अलमारी/वार्डरोब: 7 फीट ऊंचाई और 4 से 8 फीट चौड़ाई (लगभग 28 से 56 स्क्वायर फीट)\n"
                    f"• बेड: क्वीन साइज़ (5 x 6.5 फीट) और किंग साइज़ (6 x 6.5 फीट)\n"
                    f"• सोफा: 3-सीटर लगभग 6.5 फीट, 5-सीटर (3+1+1) लगभग 10-12 फीट\n\n"
                    f"सबसे अच्छी बात यह है कि हमारी मास्टर कारीगर टीम अहमदाबाद में आपके घर आकर *100% फ्री लेज़र से नाप* ले लेगी और साथ में असली लकड़ी व लैमिनेट के सैम्पल्स भी दिखा देगी! 📐🪵\n\n"
                    f"क्या हम इस *शनिवार सुबह 11:30 बजे* या *रविवार शाम 4:00 बजे* 15 मिनट की फ्री नाप विज़िट तय कर लें? 😊"
                )
            return (
                f"No worries at all {name_title}! You do not need to worry about technical measurements. 📏\n\n"
                f"Here are common standard dimensions for reference:\n"
                f"• Wardrobe: 7ft height by 4ft to 8ft width (roughly 28 to 56 sq.ft.)\n"
                f"• Bed: Queen Size (5 x 6.5 ft) or King Size (6 x 6.5 ft)\n"
                f"• Sofa: 3-Seater is approx 6.5ft, 5-Seater (3+1+1) is approx 10–12ft\n\n"
                f"Best of all, our master artisan team provides a *100% complimentary laser measurement visit* anywhere in Ahmedabad, bringing physical wood swatches and finish samples to your home! 📐🪵\n\n"
                f"Shall we book a quick 15-minute visit this *Saturday at 11:30 AM* or *Sunday at 4:00 PM*? 😊"
            )

        # 7d. Consultative Guidance: Customer has a small / low budget
        is_small_budget = any(
            k in text_lower for k in [
                "small budget", "low budget", "tight budget", "low cost", "budget constraint", "less budget", "inexpensive",
                "suggest something for low", "suggest something for small", "budget problem", "budget is low",
                "ઓછું બજેટ", "ઓછા બજેટ", "ઓછુ બજેટ", "સસ્તો વિકલ્પ", "સસ્તું બતાવો", "બજેટ ઓછું છે", "બજેટ ટાઇટ", "નાનું બજેટ",
                "कम बजट", "छोटा बजट", "सस्ता ऑप्शन", "सस्ता फर्नीचर", "बजट कम है", "बजट टाइट है", "कम पैसे", "बजट सीमित"
            ]
        ) and not has_new_budget_number
        if is_small_budget:
            if lang == "gu":
                return (
                    f"હું તમારા બજેટનો સંપૂર્ણ આદર કરું છું {name_title}! 🙏 ઓછા બજેટમાં પણ ટકાઉ ફર્નિચર બનાવવા માટે અમારા કારીગર સૂચનો:\n\n"
                    f"1. *ઇકોનોમિક પેકેજ*: કોમર્શિયલ MR પ્લાય અથવા ગ્રીન HDHMR બોર્ડ સાથે 0.8mm એન્ટી-સ્ક્રેચ લેમિનેટ (આશરે ₹1,150/ચોરસ ફૂટ).\n"
                    f"2. *સ્લાઇડિંગના બદલે હિન્જ્ડ દરવાજા*: મોંઘા સ્લાઇડિંગ ટ્રેક વગર ક્લાસિક સોફ્ટ-ક્લોઝ હિન્જીસ વાપરીને ₹10,000 થી ₹15,000 ની બચત થાય છે.\n"
                    f"3. *પલંગમાં હાઇડ્રોલિકના બદલે ડ્રોઅર્સ*: બોટમ ડ્રોઅર્સ રાખીને ₹12,000 સુધીની બચત થઈ શકે છે.\n\n"
                    f"તમે આશરે કેટલા બજેટમાં પ્લાન કરી રહ્યા છો જેથી અમે ચોક્કસ ડિઝાઇન સૂચવી શકીએ? 🪵"
                )
            elif lang == "hi":
                return (
                    f"हम आपके बजट का पूरा सम्मान करते हैं {name_title}! 🙏 कम बजट में भी मजबूत और टिकाऊ फर्नीचर बनाने के कारीगर तरीके:\n\n"
                    f"1. *इकोनॉमिक पैकेज*: कमर्शियल MR प्लाई या ग्रीन HDHMR बोर्ड के साथ 0.8mm एंटी-स्क्रैच लैमिनेट (लगभग ₹1,150/स्क्वायर फीट)।\n"
                    f"2. *स्लाइडिंग की जगह हिंग्ड दरवाजे*: महंगे स्लाइडिंग हार्डवेयर के बदले क्लासिक सॉफ्ट-क्लोज़ कब्जों से ₹10,000 से ₹15,000 की सीधी बचत होती है।\n"
                    f"3. *बेड में हाइड्रोलिक के बदले स्टोरेज दराज*: बॉटम ड्रॉअर बनाकर ₹12,000 तक की बचत हो सकती है।\n\n"
                    f"आप अंदाज़न कितने बजट में प्लान कर रहे हैं ताकि हम उसी अनुसार सही डिज़ाइन बताएं? 🪵"
                )
            return (
                f"I completely respect your budget considerations, {name_title}! 🙏 Here is how master carpentry can give you maximum durability on a modest budget:\n\n"
                f"1. *Economical Core*: Commercial MR Plywood or Green HDHMR board with 0.8mm anti-scratch laminate (approx. ₹1,150/sq.ft.).\n"
                f"2. *Hinged Shutters vs Expensive Sliders*: Classic soft-close hinged doors save ₹10,000 to ₹15,000 on imported sliding hardware without compromising aesthetics.\n"
                f"3. *Storage Drawers vs Hydraulic Lift*: Underbed sliding drawers save up to ₹12,000 compared to gas-lift pumps.\n\n"
                f"What approximate budget range are you comfortable with, so we can tailor the design for you? 🪵"
            )

        # 7e. Consultative Guidance: Customer wants a premium kitchen but doesn't understand materials
        is_premium_kitchen_query = "kitchen" in text_lower and any(
            k in text_lower for k in [
                "premium", "don't understand", "dont understand", "samajh nahi", "samjan nathi", "material", "explain", "materials"
            ]
        )
        if is_premium_kitchen_query:
            if lang == "gu":
                return (
                    "લક્ઝરી પ્રીમિયમ કિચન માટેનું સાચું મટિરિયલ કોમ્બિનેશન સરળ ભાષામાં સમજીએ: 🪵✨\n\n"
                    "1. *કારકસ (અંદરની બોડી)*: 18mm IS 710 BWP મરીન પ્લાય (૭૨ કલાક ઉકળતા પાણીમાં ટેસ્ટ થયેલ — સિંક નીચે પણ ક્યારેય સડશે કે ફૂલશે નહીં).\n"
                    "2. *શટર્સ (બહારના દરવાજા)*: સીમલેસ હાઈ-ગ્લોસ એક્રેલિક (કાચ જેવો ચમકતો લુક) અથવા 4-કોટ ઇટાલિયન PU પોલિશ (કોઈ એજ-બેન્ડિંગ સાંધા વગર).\n"
                    "3. *હાર્ડવેર*: હેટીચ જર્મન ટેન્ડમ બોક્સ સોફ્ટ-ક્લોઝ ડ્રોઅર્સ (30–50 કિલો વજન ક્ષમતા) અને SS 304 રસ્ટ-પ્રૂફ બાસ્કેટ્સ.\n\n"
                    "આ કોમ્બિનેશન 20-25 વર્ષ સુધી નવા જેવું જ ચમકતું રહે છે. શું આપણે તમારા કિચનની સાઇઝ (જેમ કે 10x8 ft કે L-શેપ) પર ચર્ચા કરીએ? 📐"
                )
            elif lang == "hi":
                return (
                    "लक्जरी प्रीमियम किचन के लिए सबसे सही मटेरियल कॉम्बिनेशन आसान भाषा में समझिए: 🪵✨\n\n"
                    "1. *कारकस (अंदर का ढांचा)*: 18mm IS 710 BWP मरीन प्लाई (72 घंटे उबलते पानी में टेस्ट की हुई — सिंक के नीचे भी कभी फूलेगी या सड़ेगी नहीं)।\n"
                    "2. *शटर्स (बाहर के पल्ले)*: सीमलेस हाई-ग्लोस ऐक्रेलिक (कांच जैसी चमक) या 4-कोट इटैलियन PU पॉलिश (बिना किसी जोड़ या किनारी लाइन के)।\n"
                    "3. *हार्डवेयर*: हेटीच जर्मन टेंडेम बॉक्स सॉफ्ट-क्लोज़ दराज (30 से 50 किलो वजन उठाने की क्षमता) और SS 304 रस्ट-प्रूफ बास्केट।\n\n"
                    "यह कॉम्बिनेशन 20-25 साल तक बिल्कुल नया रहता है। क्या हम आपकी किचन की साइज़ (जैसे 10x8 फीट या L-शेप) पर बात करें? 📐"
                )
            return (
                "Here is how a truly premium modular kitchen is engineered in simple everyday terms: 🪵✨\n\n"
                "1. *Carcass (Internal Frame)*: Calibrated 18mm IS 710 BWP Marine Plywood (tested to withstand 72 hours in boiling water — will never swell or rot under the sink).\n"
                "2. *Shutters (External Facade)*: High-Gloss Seamless Acrylic (glass-like reflective depth) or 4-Coat Italian PU Finish with zero edge-banding seams.\n"
                "3. *Hardware*: Hettich German Tandem soft-close drawer systems (rated for 30kg–50kg loads) and SS 304 anti-rust wire baskets.\n\n"
                "This setup delivers a 20 to 25+ year lifespan with flawless glide. What are the approximate dimensions of your kitchen (e.g. 10x8 ft, L-shape, or parallel)? 📐"
            )

        # 7f. Consultative Guidance: Customer asks for packages / options / 3 levels
        is_package_inquiry = any(
            k in text_lower for k in [
                "3 package", "three package", "3 tier", "three tier", "packages", "options", "three levels", "3 levels", "tiers",
                "economical standard premium", "પેકેજ", "ઓપ્શન્સ", "વિકલ્પ", "વિકલ્પો", "पैकेज", "ऑप्शन", "विकल्प"
            ]
        )
        if is_package_inquiry:
            return format_three_tier_message(session.project_type or "Custom Wardrobe", 80.0, lang)


        # 6. Customer provided Dimensions & Requirements -> Approximate Budget, Timeline in Days, then Slot Booking
        multi_dim_options = parse_all_dimension_options(text_lower, session.dimensions)
        if len(multi_dim_options) >= 2 and (session.appointment_status not in ("requested", "confirmed") or has_carpentry_inquiry):
            is_virt = getattr(session, "consultation_mode", "in_person") == "virtual"
            if session.appointment_status == "confirmed":
                closing_en = f"*(Since your home visit is already confirmed for *{session.appointment_slot}*, our master artisan team will also inspect both dimension options with you! 📐🪵)*"
                closing_hi = f"*(नोट: चूंकि आपकी विज़िट पहले से ही *{session.appointment_slot}* के लिए तय है, हमारी टीम दोनों नाप विकल्पों का मुआयना करेगी! 📐🪵)*"
                closing_gu = f"*(નોંધ: તમારી મુલાકાત *{session.appointment_slot}* માટે પહેલેથી જ નક્કી છે, એટલે અમારી ટીમ બંને માપના વિકલ્પોનું નિરીક્ષણ કરશે! 📐🪵)*"
            elif is_virt:
                closing_en = "Since you prefer finalizing directly in chat, which size would you like to proceed with? You can also share 2–3 room photos whenever convenient so our artisan team can verify skirting and switchboard clearances! 📸🪵"
                closing_hi = "चूंकि आप चैट पर ही फाइनल करना चाहते हैं, आप किस साइज़ के साथ आगे बढ़ना चाहेंगे? कमरे की 2-3 फोटो भी भेज सकते हैं ताकि हम क्लीयरेंस देख लें! 📸🪵"
                closing_gu = "તમે ચેટમાં જ ફાઇનલ કરવા માંગતા હોવાથી, તમે કઈ સાઇઝ સાથે આગળ વધવા માંગો છો? અનુકૂળતા મુજબ તમે રૂમના 2-3 ફોટા પણ મોકલી શકો છો! 📸🪵"
            else:
                closing_en = "Shall we arrange a free 15-minute measurement visit this *Saturday at 11:30 AM* or *Sunday at 4:00 PM* so we can check wall levels and show you finish swatches? 📐🪵"
                closing_hi = "दीवार का सही नाप लेने के लिए क्या हम इस *शनिवार सुबह 11:30 बजे* या *रविवार शाम 4:00 बजे* 15 मिनट की फ्री नाप विज़िट रख लें? 📐🪵"
                closing_gu = "દીવાલનું લેવલ અને સાચું માપ લેવા માટે શું અમે આ *શનિવારે સવારે 11:30 વાગ્યે* કે *રવિવારે સાંજે 4:00 વાગ્યે* ફ્રી માપણી માટે આવીએ? 📐🪵"

            closing = closing_gu if lang == "gu" else (closing_hi if lang == "hi" else closing_en)
            return format_multi_dimension_comparison(
                options=multi_dim_options,
                project_type=session.project_type,
                lang=lang,
                name_title=name_title,
                closing=closing,
                session_preferred_materials=session.preferred_materials,
                text_lower=text_lower,
                session=session,
            )

        dim_in_curr_msg = bool(
            re.search(r"(\d+(?:\.\d+)?\s*(?:ft|feet|inch|in|m|meter|ફૂટ|ફીટ|फुट|फीट)?\s*(?:x|X|×|\*|by|બાય|बाय)\s*\d+)", text_lower)
            or re.search(r"\b(\d+)\s*[-]?\s*(?:seater|seat|sofa|chair|chairs|ખુરશી|કુર્સી|સોફા)\b", text_lower)
            or bool(re.search(r"\b(\d+(?:\.\d+)?)\s*(?:sqft|sq\.ft|sq\s*ft|square\s*feet|ચોરસ\s*ફૂટ|સ્ક્વેર\s*ફીટ|स्क्वायर\s*फीट)\b", text_lower))
            or any(w in text_lower for w in ["seater", "સીટર", "सीटर", "king size", "queen size", "l-shape", "l shape"])
        )
        is_asking_quote = any(q in text_lower for q in [
            "price", "cost", "rate", "bhav", "quote", "quotation", "kitna", "ketla", "final price", "last price",
            "ભાવ", "કિંમત", "ખર્ચ", "ભાવ કેટલો",
            "भाव", "कीमत", "खर्च", "कितना होगा", "कितना आएगा"
        ])
        has_dimensions = dim_in_curr_msg or (bool(session.dimensions) and is_asking_quote)

        if session.project_type and has_dimensions and (session.appointment_status not in ("requested", "confirmed") or has_carpentry_inquiry):
            dim_info = parse_dimension_details(session.dimensions, text_lower)
            quote = calculate_turnkey_quote(session.project_type, dim_info, lang)
            p_name = session.project_type or "Custom Furniture"
            dim_str = session.dimensions or f"{int(quote.get('sqft', 80))} sq.ft."
            is_virt = getattr(session, "consultation_mode", "in_person") == "virtual"

            if session.appointment_status == "confirmed":
                closing_en = f"*(Since your home visit is already confirmed for *{session.appointment_slot}*, our master artisan team will also inspect this space and bring physical finish samples with us! 📐🪵)*"
                closing_hi = f"*(नोट: चूंकि आपकी विज़िट पहले से ही *{session.appointment_slot}* के लिए तय है, हमारी टीम इसके लिए भी जगह का सटीक नाप और मटेरियल सैंपल साथ ले आएगी! 📐🪵)*"
                closing_gu = f"*(નોંધ: તમારી મુલાકાત *{session.appointment_slot}* માટે પહેલેથી જ નક્કી છે, એટલે અમારી ટીમ આના માટે પણ જગ્યાનું માપ અને મટિરિયલ સેમ્પલ્સ સાથે લાવશે! 📐🪵)*"
            elif is_virt:
                closing_en = "Since you prefer finalizing directly in chat, would you like to confirm this order right here? You can also share 2–3 room photos whenever convenient so our artisan team can verify skirting and switchboard clearances! 📸🪵"
                closing_hi = "चूंकि आप चैट पर ही फाइनल करना चाहते हैं, क्या हम इस कोटेशन पर आगे बढ़ें? जब भी सुविधा हो, कमरे की 2-3 फोटो भी भेज सकते हैं ताकि हम स्कर्टिंग व स्विचबोर्ड क्लीयरेंस देख लें! 📸🪵"
                closing_gu = "તમે ચેટમાં જ ફાઇનલ કરવા માંગતા હોવાથી, શું આપણે આ ક્વોટેશન સાથે આગળ વધીએ? અનુકૂળતા મુજબ તમે રૂમના 2-3 ફોટા પણ મોકલી શકો છો જેથી સ્કીર્ટિંગ અને સ્વિચબોર્ડ ચેક થઈ જાય! 📸🪵"
            else:
                closing_en = "Shall we arrange a free 15-minute measurement visit this *Saturday at 11:30 AM* or *Sunday at 4:00 PM* so we can check wall levels and show you finish swatches? 📐🪵"
                closing_hi = "दीवार का सही नाप लेने के लिए क्या हम इस *शनिवार सुबह 11:30 बजे* या *रविवार शाम 4:00 बजे* 15 मिनट की फ्री नाप विज़िट रख लें? 📐🪵"
                closing_gu = "દીવાલનું લેવલ અને સાચું માપ લેવા માટે શું અમે આ *શનિવારે સવારે 11:30 વાગ્યે* કે *રવિવારે સાંજે 4:00 વાગ્યે* ફ્રી માપણી માટે આવીએ? 📐🪵"

            l = int(dim_info.get("length") or 0)
            w = int(dim_info.get("width") or 0)
            unit_name = dim_info.get("unit") or "ft"
            is_unit_explicit = dim_info.get("unit_specified", False) or getattr(session, "unit_confirmed", False)
            sqft_num = int(quote.get("sqft", (l * w if l and w else 80)))

            if l and w:
                meas_header_en = (
                    f"📐 *Interpreted Dimensions & Calculated Area Confirmation*:\n"
                    f"• Height: {l} {unit_name}\n"
                    f"• Width: {w} {unit_name}\n"
                    f"• Unit: Feet ({unit_name}) " + ("*(Confirmed)*" if is_unit_explicit else "*(Please confirm if in feet, inches, or mm)*") + "\n"
                    f"• Calculated Area: {l} {unit_name} (Height) × {w} {unit_name} (Width) = *{sqft_num} sq.ft.* (Standard 2 ft internal depth)\n\n"
                )
                meas_header_hi = (
                    f"📐 *नाप और क्षेत्रफल स्पष्टीकरण (Measurement Breakdown)*:\n"
                    f"• ऊंचाई (Height): {l} {unit_name}\n"
                    f"• चौड़ाई (Width): {w} {unit_name}\n"
                    f"• यूनिट (Unit): फीट ({unit_name}) " + ("*(पुष्ट)*" if is_unit_explicit else "*(कृपया पुष्टि करें: फीट, इंच या mm)*") + "\n"
                    f"• निकाला गया क्षेत्रफल (Calculated Area): {l} × {w} = *{sqft_num} sq.ft.* (मानक 2 फीट गहराई)\n\n"
                )
                meas_header_gu = (
                    f"📐 *માપ અને ક્ષેત્રફળ પુષ્ટિકરણ (Measurement Breakdown)*:\n"
                    f"• ઊંચાઈ (Height): {l} {unit_name}\n"
                    f"• પહોળાઈ (Width): {w} {unit_name}\n"
                    f"• યુનિટ (Unit): ફૂટ ({unit_name}) " + ("*(કન્ફર્મ)*" if is_unit_explicit else "*(કૃપા કરીને પુષ્ટિ કરો: ફૂટ, ઇંચ કે mm)*") + "\n"
                    f"• ગણતરી કરેલ ક્ષેત્રફળ (Calculated Area): {l} × {w} = *{sqft_num} ચોરસ ફૂટ* (પ્રમાણભૂત 2 ફૂટ ઊંડાઈ)\n\n"
                )
            else:
                meas_header_en = f"Got your measurements, {name_title}! {dim_str} comes to around {sqft_num} sq.ft.\n\n"
                meas_header_hi = f"नाप समझ आ गया {name_title}! {dim_str} यानी लगभग {sqft_num} स्क्वायर फीट।\n\n"
                meas_header_gu = f"માપ મળી ગયું {name_title}! {dim_str} એટલે આશરે {sqft_num} ચોરસ ફૂટ.\n\n"

            if quote.get("type") == "cabinet_wardrobe":
                is_teak = any("teak" in m.lower() or "sagwan" in m.lower() for m in session.preferred_materials) or any(k in text_lower for k in ["teak", "sagwan", "sag", "સાગ", "સાંગવાન", "सागवान"])
                is_sheesham = any("sheesham" in m.lower() or "rosewood" in m.lower() for m in session.preferred_materials) or any(k in text_lower for k in ["sheesham", "shisham", "rosewood", "સીસમ", "શીશમ", "शीशम"])

                if is_teak:
                    tot_t = quote.get("total_teak", int(round(quote['sqft'] * 2400)))
                    rate_t = quote.get("rate_teak", 2400)
                    if lang == "gu":
                        return (
                            f"માપ અને મટિરિયલની પસંદગી મળી ગઈ, {name_title}!\n\n"
                            f"{meas_header_gu}"
                            f"• *સોલિડ સાગવાન (મજબૂત ચૂલ-સાંધા જોઈન્ટ્સ અને 4-કોટ PU પોલિશ)*: {sqft_num} ચોરસ ફૂટ × ₹{rate_t} = *₹{tot_t:,} નેટ* (આશરે ₹{rate_t}/ચોરસ ફૂટ)\n"
                            f"• *(અથવા 18mm IS 710 મરીન પ્લાય અને 1mm લેમિનેટમાં: ₹{quote['total_lam']:,} નેટ / આશરે ₹{quote['rate_lam']}/ચોરસ ફૂટ)*\n\n"
                            f"આમાં 100% સીઝન્ડ સાગ, હેટીચ જર્મન ફિટિંગ્સ, કારીગરી, ટ્રાન્સપોર્ટ અને સાઇટ ફિટિંગ બધું જ આવી ગયું, કોઈ વધારાનો ખર્ચ નથી. વર્કશોપમાં {quote['timeline']} લાગે છે.\n\n"
                            f"{closing_gu}"
                        )
                    elif lang == "hi":
                        return (
                            f"नाप और मटेरियल की पसंद मिल गई, {name_title}!\n\n"
                            f"{meas_header_hi}"
                            f"• *सॉलिड सागवान (मजबूत चूल जोड़ और 4-कोट PU पॉलिश सहित)*: {sqft_num} sq.ft × ₹{rate_t} = *₹{tot_t:,} नेट* (लगभग ₹{rate_t}/स्क्वायर फीट)\n"
                            f"• *(अथवा 18mm IS 710 मरीन प्लाई व 1mm लैमिनेट में: ₹{quote['total_lam']:,} नेट / लगभग ₹{quote['rate_lam']}/स्क्वायर फीट)*\n\n"
                            f"इसमें पूरा सीजन्ड सागवान, जर्मन सॉफ्ट-क्लोज़ फिटिंग्स, कुशल कारीगरी, डिलीवरी और ऑन-साइट फिटिंग सब शामिल है, अलग से कोई खर्च नहीं लगेगा। वर्कशॉप में {quote['timeline']} लगते हैं।\n\n"
                            f"{closing_hi}"
                        )
                    return (
                        f"Got your measurements and material preference, {name_title}!\n\n"
                        f"{meas_header_en}"
                        f"• *Solid Teak Wood (with 4-coat PU polish & mortise joinery)*: {sqft_num} sq.ft × ₹{rate_t} = *₹{tot_t:,} net* (around ₹{rate_t}/sq.ft)\n"
                        f"• *(Or in 18mm IS 710 Marine Ply with 1mm Laminate: ₹{quote['total_lam']:,} net / around ₹{quote['rate_lam']}/sq.ft)*\n\n"
                        f"This is turn-key all-inclusive of seasoned hardwood timber, German soft-close fittings, skilled craftsmanship, transport, and complete fitting with zero hidden charges. Workshop completion takes about {quote['timeline']}.\n\n"
                        f"{closing_en}"
                    )

                if lang == "gu":
                    return (
                        f"માપ મળી ગયું {name_title}!\n\n"
                        f"{meas_header_gu}"
                        f"18mm IS 710 વોટરપ્રૂફ મરીન પ્લાય અને હેટીચ જર્મન સોફ્ટ-ક્લોઝ ફિટિંગ્સ સાથે:\n"
                        f"- 1mm એન્ટી-સ્ક્રેચ લેમિનેટમાં કુલ ખર્ચ: {sqft_num} ચોરસ ફૂટ × ₹{quote['rate_lam']} = આશરે *₹{quote['total_lam']:,}* નેટ (આશરે ₹{quote['rate_lam']}/ચોરસ ફૂટ).\n"
                        f"- પ્રીમિયમ 4-કોટ PU પોલિશમાં: {sqft_num} ચોરસ ફૂટ × ₹{quote['rate_pu']} = આશરે *₹{quote['total_pu']:,}* નેટ (આશરે ₹{quote['rate_pu']}/ચોરસ ફૂટ).\n\n"
                        f"આમાં મટિરિયલ, મજૂરી, ટ્રાન્સપોર્ટ અને સાઇટ ફિટિંગ બધું જ આવી ગયું, કોઈ વધારાનો ખર્ચ નથી. વર્કશોપમાં {quote['timeline']} લાગે છે.\n\n"
                        f"{closing_gu}"
                    )
                elif lang == "hi":
                    return (
                        f"नाप समझ आ गया {name_title}!\n\n"
                        f"{meas_header_hi}"
                        f"18mm IS 710 वाटरप्रूफ मरीन प्लाई और हेटिच जर्मन सॉफ्ट-क्लोज़ फिटिंग्स के साथ:\n"
                        f"- 1mm एंटी-स्क्रैच लैमिनेट में कुल खर्च: {sqft_num} sq.ft × ₹{quote['rate_lam']} = लगभग *₹{quote['total_lam']:,}* नेट (लगभग ₹{quote['rate_lam']}/स्क्वायर फीट)।\n"
                        f"- प्रीमियम 4-कोट PU पॉलिश में: {sqft_num} sq.ft × ₹{quote['rate_pu']} = लगभग *₹{quote['total_pu']:,}* नेट (लगभग ₹{quote['rate_pu']}/स्क्वायर फीट)।\n\n"
                        f"इसमें पूरा मटेरियल, फिटिंग्स, कुशल लेबर, डिलीवरी और ऑन-साइट फिटिंग सब शामिल है, अलग से कोई खर्च नहीं लगेगा। वर्कशॉप में {quote['timeline']} लगते हैं।\n\n"
                        f"{closing_hi}"
                    )
                return (
                    f"Got your measurements, {name_title}!\n\n"
                    f"{meas_header_en}"
                    f"In 18mm IS 710 waterproof marine ply with Hettich German soft-close fittings:\n"
                    f"- In 1mm anti-scratch laminate, total cost: {sqft_num} sq.ft × ₹{quote['rate_lam']} = around *₹{quote['total_lam']:,}* net (around ₹{quote['rate_lam']}/sq.ft).\n"
                    f"- In premium 4-coat PU polish: {sqft_num} sq.ft × ₹{quote['rate_pu']} = around *₹{quote['total_pu']:,}* net (around ₹{quote['rate_pu']}/sq.ft).\n\n"
                    f"This is turn-key all-inclusive of raw materials, German hardware, workshop carpentry, transport, and complete site fitting with zero hidden charges. Workshop completion takes about {quote['timeline']}.\n\n"
                    f"{closing_en}"
                )
            elif quote.get("type") == "kitchen":
                sqft_val = int(quote["sqft"])
                tot = quote["total"]
                rate = quote.get("rate", 1850)
                b = quote.get("breakdown", {})
                mat_val = b.get("materials", int(tot * 0.46))
                fit_val = b.get("fittings", int(tot * 0.23))
                fin_val = b.get("finish", int(tot * 0.15))
                lab_val = b.get("labour", int(tot * 0.13))
                trans_val = b.get("transport", tot - (mat_val + fit_val + fin_val + lab_val))

                if lang == "gu":
                    return (
                        f"માપ અને સ્પેસિફિકેશન મળી ગયા, {name_title}! {dim_str} એટલે આશરે *{sqft_val} ચોરસ ફૂટ* મોડ્યુલર કિચન. 🍳✨\n\n"
                        f"{meas_header_gu}"
                        f"18mm IS 710 BWP બોઈલિંગ વોટરપ્રૂફ મરીન પ્લાય અને હેટીચ (Hettich) જર્મન સોફ્ટ-ક્લોઝ ટેન્ડમ બોક્સ સાથે:\n"
                        f"• *ટર્ન-કી અંદાજિત કિંમત*: {sqft_val} ચોરસ ફૂટ × ₹{rate} = *₹{tot:,} નેટ* (આશરે ₹{rate}/ચોરસ ફૂટ)\n\n"
                        f"📦 *આમાં શું સામેલ છે*:\n"
                        f"- વોટરપ્રૂફ મરીન પ્લાય બોડી & શટર્સ (₹{mat_val:,})\n"
                        f"- જર્મન સોફ્ટ-ક્લોઝ ટેન્ડમ બોક્સ & SS 304 બાસ્કેટ્સ (₹{fit_val:,})\n"
                        f"- 1mm એન્ટી-સ્ક્રેચ સીમલેસ એક્રેલિક / લેમિનેટ ફિનિશ (₹{fin_val:,})\n"
                        f"- વર્કશોપ મશીન ક્રાફ્ટિંગ અને લેબર (₹{lab_val:,})\n"
                        f"- ઘર સુધી સુરક્ષિત ટ્રાન્સપોર્ટ અને સાઇટ એસેમ્બલી (₹{trans_val:,})\n\n"
                        f"વર્કશોપમાં {quote['timeline']} લાગે છે. સાઇટ પર કોઈ છુપો ખર્ચ નથી.\n\n"
                        f"{closing_gu}"
                    )
                elif lang == "hi":
                    return (
                        f"नाप और स्पेसिफिकेशन्स मिल गए, {name_title}! {dim_str} यानी लगभग *{sqft_val} स्क्वायर फीट* मॉड्युलर किचन। 🍳✨\n\n"
                        f"{meas_header_hi}"
                        f"18mm IS 710 BWP बॉइलिंग वाटरप्रूफ मरीन प्लाई और हेटीच जर्मन सॉफ्ट-क्लोज़ टेंडेम बॉक्स के साथ:\n"
                        f"• *टर्न-की अनुमानित लागत*: {sqft_val} स्क्वायर फीट × ₹{rate} = *₹{tot:,} नेट* (लगभग ₹{rate}/स्क्वायर फीट)\n\n"
                        f"📦 *इसमें क्या-क्या शामिल है*:\n"
                        f"- वाटरप्रूफ मरीन प्लाई कारकस व पल्ले (₹{mat_val:,})\n"
                        f"- जर्मन सॉफ्ट-क्लोज़ टेंडेम बॉक्स व SS 304 बास्केट (₹{fit_val:,})\n"
                        f"- 1mm एंटी-स्क्रैच सीमलेस ऐक्रेलिक / लैमिनेट फिनिश (₹{fin_val:,})\n"
                        f"- वर्कशॉप प्रिसिजन लेबर व कारीगरी (₹{lab_val:,})\n"
                        f"- डोरस्टेप सुरक्षित ट्रांसपोर्ट व ऑन-साइट फिटिंग (₹{trans_val:,})\n\n"
                        f"वर्कशॉप में {quote['timeline']} लगते हैं। साइट पर कोई अतिरिक्त छुपा चार्ज नहीं लगेगा।\n\n"
                        f"{closing_hi}"
                    )
                return (
                    f"Got your specifications, {name_title}! {dim_str} comes to around *{sqft_val} sq.ft* for Modular Kitchen. 🍳✨\n\n"
                    f"{meas_header_en}"
                    f"In 18mm IS 710 BWP Boiling Waterproof Marine Ply with Hettich German soft-close tandem boxes:\n"
                    f"• *Turn-key Estimate (Budget Guide)*: {sqft_val} sq.ft × ₹{rate} = *₹{tot:,} net* (around ₹{rate}/sq.ft)\n\n"
                    f"📦 *Turn-key All-Inclusive Scope*:\n"
                    f"- 18mm Boiling Water Proof Marine Ply Carcass & Shutters (₹{mat_val:,})\n"
                    f"- Hettich German Soft-Close Tandem Boxes & SS 304 Wire Baskets (₹{fit_val:,})\n"
                    f"- 1mm Anti-Scratch Acrylic / High-Pressure Laminate Finish (₹{fin_val:,})\n"
                    f"- Precision Workshop Fabrication & Joinery Labour (₹{lab_val:,})\n"
                    f"- Safe Doorstep Transport & Complete On-site Assembly (₹{trans_val:,})\n\n"
                    f"• *Timeline*: Workshop completion takes about {quote['timeline']} with zero hidden charges.\n\n"
                    f"{closing_en}"
                )
            else:
                price_est, timeline_est = get_price_and_timeline_estimate(session.project_type, session.dimensions, lang)
                p_lower = (session.project_type or "").lower()
                if any(k in p_lower for k in ["sofa", "couch", "સોફા", "सोफा"]):
                    spec_en = "We use seasoned solid timber (Teak/Sheesham) and 40D high-density cushions with washable covers."
                    spec_hi = "हम सीजन्ड सागवान/शीशम लकड़ी और 40D हाई-डेंसिटी कुशन इस्तेमाल करते हैं।"
                    spec_gu = "અમે સીઝન્ડ સાગ/શીશમ લાકડું અને 40D હાઈ-ડેન્સિટી કુશન્સ વાપરીએ છીએ."
                elif any(k in p_lower for k in ["bed", "palang", "પલંગ", "पलंग"]):
                    spec_en = "We use 18mm IS 710 boiling water proof ply, heavy-duty hydraulic gas lifts, and 4-coat PU finish."
                    spec_hi = "हम 18mm IS 710 वाटरप्रूफ मरीन प्लाई, हैवी-ड्यूटी हाइड्रोलिक पंप और 4-कोट PU पॉलिश इस्तेमाल करते हैं।"
                    spec_gu = "અમે 18mm IS 710 વોટરપ્રૂફ મરીન પ્લાય, હેવી હાઇડ્રોલિક પંપ અને 4-કોટ PU પોલિશ વાપરીએ છીએ."
                elif any(k in p_lower for k in ["dining", "table", "ટેબલ", "मेज"]):
                    spec_en = "We use seasoned CP Teak or Sheesham with mortise-and-tenon joinery and heat-resistant PU finish."
                    spec_hi = "हम सीजन्ड सीपी सागवान या शीशम में पारंपरिक चूल जोड़ और हीट-रेसिस्टेंट PU पॉलिश इस्तेमाल करते हैं।"
                    spec_gu = "અમે સીઝન્ડ સીપી સાગ કે શીશમમાં મજબૂત સાંધા અને હીટ-રેસિસ્ટન્ટ PU પોલિશ વાપરીએ છીએ."
                elif any(k in p_lower for k in ["chair", "chairs", "ખુરશી", "કુર્સી", "कुर्सी"]):
                    spec_en = "We use seasoned solid Teak/Sheesham with mortise joinery and 40D high-resilience foam."
                    spec_hi = "हम सीजन्ड सॉलिड सागवान/शीशम में मजबूत जोड़ और 40D कुशन इस्तेमाल करते हैं।"
                    spec_gu = "અમે સીઝન્ડ સોલિડ સાગ/શીશમમાં મજબૂત જોઈન્ટ્સ અને 40D કુશન વાપરીએ છીએ."
                elif any(k in p_lower for k in ["door", "darwaza", "દરવાજો", "દરવાજા", "दरवाजा"]):
                    spec_en = "We use 100% seasoned CP/Burma Teak with matching chaukhat frame and brass/SS hardware."
                    spec_hi = "हम 100% सीजन्ड सीपी/बर्मा सागवान, मैचिंग चौखट और ब्रास/SS हार्डवेयर इस्तेमाल करते हैं।"
                    spec_gu = "અમે 100% સીઝન્ડ સીપી/બર્મા સાગ, મેચિંગ ચોખટ અને બ્રાસ/SS હાર્ડવેર વાપરીએ છીએ."
                else:
                    spec_en = "We use seasoned timber and certified IS grade plywood with precision machine crafting."
                    spec_hi = "हम सीजन्ड लकड़ी और सर्टिफाइड IS ग्रेड प्लाईवुड के साथ प्रिसिजन मशीन क्राफ्टिंग करते हैं।"
                    spec_gu = "અમે સીઝન્ડ લાકડું અને પ્રમાણિત IS ગ્રેડ પ્લાયવુડ સાથે પ્રિસિઝન મશીન ક્રાફ્ટિંગ કરીએ છીએ."

                if session.appointment_status == "confirmed":
                    ask_visit_en = f"*(Since your home visit is already confirmed for *{session.appointment_slot}*, our master artisan team will also inspect this space and bring physical material samples with us! 📐🪵)*"
                    ask_visit_hi = f"*(नोट: चूंकि आपकी विज़िट पहले से ही *{session.appointment_slot}* के लिए तय है, हमारी टीम इसके लिए भी जगह का सटीक नाप ले लेगी और सैंपल साथ ले आएगी! 📐🪵)*"
                    ask_visit_gu = f"*(નોંધ: તમારી મુલાકાત *{session.appointment_slot}* માટે પહેલેથી જ નક્કી છે, એટલે અમારી ટીમ આના માટે પણ જગ્યાનું માપ અને મટિરિયલ સેમ્પલ્સ સાથે લાવશે! 📐🪵)*"
                else:
                    ask_visit_en = "To verify exact site measurements, shall we book a free 15-minute measurement visit this *Saturday at 11:30 AM* or *Sunday at 4:00 PM*? 📐🪵"
                    ask_visit_hi = "सटीक नाप लेने के लिए, क्या हम इस *शनिवार सुबह 11:30 बजे* या *रविवार शाम 4:00 बजे* 15 मिनट की फ्री विज़िट रख लें? 📐🪵"
                    ask_visit_gu = "સાચું માપ લેવા માટે, શું અમે આ *શનિવારે સવારે 11:30 વાગ્યે* અથવા *રવિવારે સાંજે 4:00 વાગ્યે* ફ્રી લેસર માપણી મુલાકાત ગોઠવીએ? 📐🪵"

                if lang == "gu":
                    return (
                        f"તમારી *{p_name}* ({dim_str}) ની વિગત મળી ગઈ, {name_title}! 🪵\n\n"
                        f"અમારો અંદાજિત બજેટ ભાવ {price_est} છે, અને વર્કશોપમાં {timeline_est} માં તૈયાર થઈ જાય છે. {spec_gu}\n\n"
                        f"{ask_visit_gu}"
                    )
                elif lang == "hi":
                    return (
                        f"आपकी *{p_name}* ({dim_str}) की जानकारी मिल गई, {name_title}! 🪵\n\n"
                        f"हमारा अंदाज़न बजट {price_est} आता है, और वर्कशॉप में {timeline_est} में तैयार हो जाता है। {spec_hi}\n\n"
                        f"{ask_visit_hi}"
                    )
                return (
                    f"Got your specifications for *{p_name}* ({dim_str}), {name_title}! 🪵\n\n"
                    f"Our approximate Budget Guide comes to {price_est}, with a completion Timeline of {timeline_est}. {spec_en}\n\n"
                    f"{ask_visit_en}"
                )

        # 6b. Dimensions provided but project type unknown (e.g. user starts by saying '10x10' or '10×10')
        if has_dimensions and not session.project_type and (session.appointment_status not in ("requested", "confirmed") or has_carpentry_inquiry):
            dim_info = parse_dimension_details(session.dimensions, text_lower)
            sqft = int(dim_info.get("sqft") or 100)
            dim_label = session.dimensions or f"{sqft} sq.ft."
            if lang == "gu":
                return (
                    f"તમારું માપ *{dim_label}* ({sqft} ચોરસ ફૂટ) નોંધી લીધું છે, {name_title}! 📏\n\n"
                    f"આ માપમાં તમે કયું ફર્નિચર બનાવવા માંગો છો?\n"
                    f"• *વોર્ડરોબ / કબાટ* (કુલ ખર્ચ આશરે ₹{sqft * 1380:,} થી ₹{sqft * 1750:,})\n"
                    f"• *મોડ્યુલર કિચન* (18mm વોટરપ્રૂફ મરીન પ્લાય)\n"
                    f"• *સ્ટોરેજ કેબિનેટ / ટીવી યુનિટ*\n\n"
                    f"તમારે કયું ફર્નિચર બનાવવું છે? 🪵✨"
                )
            elif lang == "hi":
                return (
                    f"आपका नाप *{dim_label}* ({sqft} स्क्वायर फीट) हमने नोट कर लिया है, {name_title}! 📏\n\n"
                    f"इस साइज में आप क्या बनवाना चाहते हैं?\n"
                    f"• *वार्डरोब / अलमारी* (टर्न-की लागत लगभग ₹{sqft * 1380:,} से ₹{sqft * 1750:,})\n"
                    f"• *मॉड्युलर किचन* (18mm वाटरप्रूफ मरीन प्लाई)\n"
                    f"• *स्टोरेज कैबिनेट / टीवी यूनिट*\n\n"
                    f"आप इनमें से क्या बनवाना पसंद करेंगे? 🪵✨"
                )
            return (
                f"Got your measurements of *{dim_label}* ({sqft} sq.ft.), {name_title}! 📏\n\n"
                f"What piece are you looking to handcraft for this space?\n"
                f"• *Fitted Wardrobe* (Turn-key ₹{sqft * 1380:,} to ₹{sqft * 1750:,})\n"
                f"• *Modular Kitchen* (IS 710 Waterproof Marine Ply)\n"
                f"• *Storage Cabinet / TV Unit*\n\n"
                f"Which one would you like to build? 🪵✨"
            )

        # Multi-Item / Full Home Room-by-Room Consultation Response
        if session.project_type and " & " in session.project_type:
            has_stage = any(n.startswith("project_stage:") for n in session.notes)
            is_new = any("new_home" in n for n in session.notes)
            stage_str_en = "new home" if is_new else ("renovation project" if has_stage else "home project")
            stage_str_hi = "नए घर" if is_new else ("रेनोवेशन प्रोजेक्ट" if has_stage else "घर के प्रोजेक्ट")
            stage_str_gu = "નવા ઘર" if is_new else ("રિનોવેશન પ્રોજેક્ટ" if has_stage else "ઘરના પ્રોજેક્ટ")
            loc_str_en = f" in {session.locality}" if session.locality else ""
            loc_str_hi = f" ({session.locality})" if session.locality else ""
            loc_str_gu = f" ({session.locality})" if session.locality else ""
            b_mention_en = f" Matching your target of around ₹{session.customer_budget:,}," if session.customer_budget else ""
            b_mention_hi = f" आपके लगभग ₹{session.customer_budget:,} के बजट अनुसार," if session.customer_budget else ""
            b_mention_gu = f" તમારા આશરે ₹{session.customer_budget:,} ના બજેટ મુજબ," if session.customer_budget else ""

            items_list = [itm.strip() for itm in session.project_type.split(" & ") if itm.strip() != "Full Home Woodwork"]
            if not items_list:
                items_list = ["Modular Kitchen", "Custom Wardrobe"]

            if lang == "gu":
                lines = [f"ખૂબ સરસ {name_title}! તમારા {stage_str_gu}{loc_str_gu} માટે {b_mention_gu} અમે વર્કશોપ-ડાયરેક્ટ કારીગરી સાથે રૂમ મુજબ અંદાજ આપીએ છીએ:\n"]
                for idx, itm in enumerate(items_list, 1):
                    pr, tm = get_price_and_timeline_estimate(itm, None, "gu")
                    lines.append(f"{idx}. *{itm}*:\n   • *અંદાજિત બજેટ*: {pr}\n   • *સમય*: *{tm}*")
                lines.append(f"\nઆમાં 18mm IS 710 મરીન પ્લાય, હેટીચ જર્મન સોફ્ટ-ક્લોઝ ફિટિંગ્સ, ટ્રાન્સપોર્ટ અને સાઇટ ફિટિંગ બધું આવી ગયું.\n\nશું અમે તમારી સાઇટ પર આવીને દીવાલનું સાચું લેવલ માપી લઈએ અને લાકડા/લેમિનેટના સેમ્પલ્સ બતાવીએ? આ ફ્રી મુલાકાત માટે શું અમે શનિવારે સવારે 11:30 વાગ્યે કે રવિવારે સાંજે 4:00 વાગ્યે આવીએ? 📐🪵")
                return "\n".join(lines)
            elif lang == "hi":
                lines = [f"बहुत बढ़िया {name_title}! आपके {stage_str_hi}{loc_str_hi} के लिए {b_mention_hi} हम सीधे वर्कशॉप से कमरों के अनुसार अंदाज़न बजट बता रहे हैं:\n"]
                for idx, itm in enumerate(items_list, 1):
                    pr, tm = get_price_and_timeline_estimate(itm, None, "hi")
                    lines.append(f"{idx}. *{itm}*:\n   • *अनुमानित बजट*: {pr}\n   • *समय*: *{tm}*")
                lines.append(f"\nइसमें 18mm IS 710 वाटरप्रूफ मरीन प्लाई, हेटिच जर्मन सॉफ्ट-क्लोज़ फिटिंग्स, डिलीवरी और ऑन-साइट फिटिंग सब शामिल है।\n\nक्या हम आपकी साइट पर आकर दीवार का सही नाप ले लें और लकड़ी व लैमिनेट के असली सैंपल्स दिखा दें? इस 15 मिनट की फ्री विज़िट के लिए क्या हम शनिवार सुबह 11:30 बजे या रविवार शाम 4:00 बजे आ जाएं? 📐🪵")
                return "\n".join(lines)
            else:
                lines = [f"Wonderful {name_title}! For your {stage_str_en}{loc_str_en},{b_mention_en} here is our room-by-room workshop estimate:\n"]
                for idx, itm in enumerate(items_list, 1):
                    pr, tm = get_price_and_timeline_estimate(itm, None, "en")
                    lines.append(f"{idx}. *{itm}*:\n   • *Approximate Budget Guide*: {pr}\n   • *Timeline*: *{tm}*")
                lines.append(f"\nThis is turn-key all-inclusive of 18mm IS 710 BWP marine ply, Hettich German soft-close hardware, skilled joinery, transport, and complete assembly with zero hidden charges.\n\nOnce you review these estimates, shall we arrange a quick free laser measurement visit at your site so we can check wall clearances and show you physical wood/finish swatches? 📐🪵")
                return "\n".join(lines)
            items_list = session.project_type.split(" & ")
            if lang == "gu":
                lines = [f"નમસ્તે {name_title}! 🙏 અમે તમારી જરૂરિયાત મુજબ આ બંને વસ્તુઓ ઉત્તમ કારીગરીથી બનાવી આપીશું:\n"]
                for idx, itm in enumerate(items_list, 1):
                    pr, tm = get_price_and_timeline_estimate(itm, None, "gu")
                    lines.append(f"{idx}. *{itm}*:\n   • *અંદાજિત બજેટ*: {pr}\n   • *સમય*: *{tm}*")
                lines.append(f"\nસચોટ માપ અને કિંમત નક્કી કરવા માટે, શું તમે આ બંનેના અંદાજિત માપ (રૂમ સાઈઝ અથવા બેઠક) જણાવી શકો છો? 📐🪵\n\n*(જો રૂબરૂ મળવાનો સમય ન હોય, તો તમે અહીં ચેટમાં રૂમ/જગ્યાના ફોટા મોકલીને પણ ઓનલાઈન ક્વોટ મેળવી શકો છો! 📸)*")
                return "\n".join(lines)
            elif lang == "hi":
                lines = [f"नमस्ते {name_title}! 🙏 हमें आपकी पसंद के अनुसार ये दोनों आइटम पूरी मजबूती से बनाने में खुशी होगी:\n"]
                for idx, itm in enumerate(items_list, 1):
                    pr, tm = get_price_and_timeline_estimate(itm, None, "hi")
                    lines.append(f"{idx}. *{itm}*:\n   • *अनुमानित बजट*: {pr}\n   • *समय*: *{tm}*")
                lines.append(f"\nसटीक कोटेशन बनाने के लिए, क्या आप दोनों का अंदाज़न साइज़ या जगह का नाप बता सकते हैं? 📐🪵\n\n*(सुझाव: अगर विज़िट का समय न हो, तो आप यहीं चैट पर कमरे की फोटो भेजकर तुरंत ऑनलाइन फाइनल कर सकते हैं! 📸)*")
                return "\n".join(lines)
            else:
                lines = [f"Namaste {name_title}! 🙏 We would be delighted to handcraft these bespoke pieces for you:\n"]
                for idx, itm in enumerate(items_list, 1):
                    pr, tm = get_price_and_timeline_estimate(itm, None, "en")
                    lines.append(f"{idx}. *{itm}*:\n   • *Approximate Budget Guide*: {pr}\n   • *Timeline*: *{tm}*")
                lines.append(f"\nTo calculate your firm turnkey quotation: What are the approximate dimensions or seating requirements for each? 📐🪵\n\n*(Tip: If you don't have time for a visit, you can also share room photos right here in chat for an instant online quote! 📸)*")
                return "\n".join(lines)

        # Check Windows / Khidkhi inquiry (when dimensions not yet provided)
        is_window_inquiry = any(w in text_lower for w in ["khidkhi", "khidki", "khidkiya", "khidkiyan", "window", "windows", "bari", "બારી", "बारी", "खिड़की", "खिड़कियां", "खिडकी"])
        if is_window_inquiry and not session.dimensions:
            session.project_type = "Custom Wooden Windows"
            qty_match = re.search(r"\b(\d+)\s*(?:windows?|khidki|khidkhi|bari|બારી|बारी|खिड़की|खिडकी)\b", text_lower) or re.search(r"(?:make|build|need|want|chahiye|જોઈએ|બનાવવી)\s*(\d+)", text_lower)
            qty = int(qty_match.group(1)) if qty_match else 1
            if qty > 1:
                price_en = f"Standard 4x4 ft seasoned CP Teak (Sagwan) windows with 5mm toughened glass and SS-304 mosquito mesh come to around ₹18,000 – ₹22,000 per window, so for {qty} windows it will be around ₹{qty * 18000:,} to ₹{qty * 22000:,} turnkey with fitting."
                price_hi = f"सीजन्ड सीपी सागवान में 5mm टफन्ड ग्लास और SS-304 मच्छर जाली पल्ले के साथ मानक 4x4 फीट की एक खिड़की लगभग ₹18,000 से ₹22,000 में तैयार होती है। {qty} खिड़कियों का फिटिंग सहित लगभग ₹{qty * 18000:,} से ₹{qty * 22000:,} का खर्च आएगा।"
                price_gu = f"સીઝન્ડ સીપી સાગવાનમાં 5mm ટફન્ડ ગ્લાસ અને SS-304 મચ્છર જાળી શટર સાથે સ્ટાન્ડર્ડ 4x4 ફૂટની એક બારી આશરે ₹18,000 થી ₹22,000 માં બને છે. {qty} બારીઓનું ફિટિંગ સહિત આશરે ₹{qty * 18000:,} થી ₹{qty * 22000:,} જેવું થશે."
            else:
                price_en = "Standard 4x4 ft seasoned CP Teak (Sagwan) window with 5mm toughened glass and SS-304 mosquito mesh shutter comes to around ₹18,000 – ₹22,000 turnkey with fitting (or around ₹1,200 – ₹1,350 per sq.ft)."
                price_hi = "सीजन्ड सीपी सागवान में 5mm टफन्ड ग्लास और SS-304 मच्छर जाली पल्ले के साथ मानक 4x4 फीट की खिड़की लगभग ₹18,000 से ₹22,000 में तैयार होती है (लगभग ₹1,200 से ₹1,350 प्रति स्क्वायर फीट)।"
                price_gu = "સીઝન્ડ સીપી સાગવાનમાં 5mm ટફન્ડ ગ્લાસ અને SS-304 મચ્છર જાળી શટર સાથે સ્ટાન્ડર્ડ 4x4 ફૂટની બારી આશરે ₹18,000 થી ₹22,000 માં તૈયાર થાય છે (આશરે ₹1,200 થી ₹1,350 પ્રતિ ચોરસ ફૂટ)."

            if lang == "gu":
                return (
                    f"નમસ્તે {name_title}! 🙏 બારીઓ બિલકુલ બની જશે.\n\n"
                    f"{price_gu}\n\n"
                    f"કારીગરીમાં 10 થી 14 દિવસ લાગે છે. તમારી બારીઓનું અંદાજિત માપ શું છે (જેમ કે 4x4 ફૂટ કે 5x4 ફૂટ)? 📐"
                )
            elif lang == "hi":
                return (
                    f"नमस्ते {name_title}! 🙏 खिड़कियां बिल्कुल बन जाएंगी।\n\n"
                    f"{price_hi}\n\n"
                    f"वर्कशॉप में 10 से 14 दिन लगते हैं। आपकी खिड़कियों का अंदाज़न साइज़ क्या है (जैसे 4x4 फीट या 5x4 फीट)? 📐"
                )
            return (
                f"Namaste {name_title}! 🙏 Yes, we make custom wooden windows.\n\n"
                f"{price_en}\n\n"
                f"It takes around 10 to 14 working days in our workshop. What are the approximate dimensions of your windows (e.g., 4x4 ft or 5x4 ft)? 📐"
            )

        # 7. Customer mentioned what they want to make (without dimensions yet) -> Budget range, Timeline, Ask for Size
        if session.project_type and not session.dimensions and (session.appointment_status not in ("requested", "confirmed") or has_carpentry_inquiry):
            p_name = session.project_type
            p_lower = p_name.lower()
            price_est, timeline_est = get_price_and_timeline_estimate(p_name, None, lang)

            # Full Home Woodwork Natural Consultation
            if any(k in p_lower for k in ["full home", "whole home", "flat", "interior", "આખા ઘર", "ઘરનું બધું", "पूरे घर", "पूरा घर"]):
                if lang == "gu":
                    name_suffix = f", {name_title}" if first_name else ""
                    return (
                        f"તમારા ઘરના પ્રોજેક્ટ માટે ખૂબ ખૂબ અભિનંદન{name_suffix}! 🏡✨ હેરિટેજ વુડવર્ક્સમાં અમે સીઝન્ડ સાગ/શીશમ લાકડું, IS 710 વોટરપ્રૂફ મરીન પ્લાય અને હેટીચ જર્મન ફિટિંગ્સ સાથે આખા ઘરનું ફર્નિચર ડાયરેક્ટ અમારા વર્કશોપમાં જ બનાવીએ છીએ.\n\n"
                        f"તમારા ઘર માટે શ્રેષ્ઠ પ્લાનિંગ કરવા માટે:\n"
                        f"૧. શું આ તમારું નવું ઘર/નવો ફ્લેટ છે, કે પછી જૂના ઘરનું રિનોવેશન છે? 🏠\n"
                        f"૨. કયા કયા રૂમનું ફર્નિચર પ્લાન કરી રહ્યા છો (જેમ કે મોડ્યુલર કિચન, માસ્ટર બેડરૂમ કબાટ, પલંગ, ડાઇનિંગ કે લિવિંગ રૂમ)?\n"
                        f"૩. આખા કામ માટે તમારું અંદાજિત બજેટ કેટલું રાખેલું છે?\n\n"
                        f"આપણે રૂમ મુજબ એક-એક કરીને આગળ વધીએ જેથી બજેટ અને ડિઝાઇન બંને તમારી પસંદગી મુજબ પરફેક્ટ બેસે! 🪵📐"
                    )
                elif lang == "hi":
                    name_suffix = f", {name_title}" if first_name else ""
                    return (
                        f"आपके घर के प्रोजेक्ट के लिए बहुत-बहुत बधाई{name_suffix}! 🏡✨ हेरिटेज वुडवर्क्स में हम सीजन्ड सागवान/शीशम लकड़ी, IS 710 वाटरप्रूफ मरीन प्लाई और हेटीच जर्मन फिटिंग्स के साथ पूरे घर का फर्नीचर सीधे हमारे वर्कशॉप में तैयार करते हैं।\n\n"
                        f"आपके घर की सही शुरुआत के लिए:\n"
                        f"1. क्या यह आपका नया घर/फ्लैट है, या मौजूदा घर का रेनोवेशन? 🏠\n"
                        f"2. शुरुआत में आप कौन से कमरों का काम प्लान करना चाहेंगे (जैसे मॉड्यूलर किचन, मास्टर बेडरूम वार्डरोब, बेड, डाइनिंग या लिविंग रूम)?\n"
                        f"3. पूरे काम के लिए आपने लगभग कितना बजट सोचा हुआ है?\n\n"
                        f"हम एक-एक कमरे के अनुसार आराम से समझ सकते हैं ताकि बजट और डिज़ाइन दोनों आपकी पसंद के अनुसार बिल्कुल सही बैठें! 🪵📐"
                    )
                name_suffix = f", {first_name} ji" if first_name else " ji"
                return (
                    f"Warmest congratulations on your home project{name_suffix}! 🏡✨ At Heritage Woodworks & Joinery, we design and handcraft complete home woodwork directly in our workshop with seasoned timber, certified IS 710 BWP marine ply, and German soft-close fittings.\n\n"
                    f"To help us guide you with the best design and budget plan:\n"
                    f"1. Is this a brand-new home/possession, or a renovation of your existing space? 🏠\n"
                    f"2. Which rooms and furniture pieces are you planning (e.g., modular kitchen, master bedroom wardrobes, hydraulic bed, living room)?\n"
                    f"3. Do you have an approximate overall budget in mind for the woodwork?\n\n"
                    f"We can go room by room to help you plan the layout, materials, and approximate budget smoothly! 🪵📐"
                )

            # Item-specific questions
            if any(k in p_lower for k in ["sofa", "couch", "સોફા", "सोफा"]):
                ask_q_en = "What seating size are you planning (e.g., 3-seater, 5-seater 3+1+1, or L-shape sectional)? 🪵"
                ask_q_hi = "आप कितने सीटर का सोफा बनवाना चाहते हैं (जैसे 3-सीटर, 5-सीटर 3+1+1, या L-शेप)? 🪵"
                ask_q_gu = "તમે કેટલા સીટરનો સોફો બનાવવા માંગો છો (જેમ કે 3-સીટર, 5-સીટર 3+1+1, કે L-શેપ)? 🪵"
            elif any(k in p_lower for k in ["chair", "chairs", "ખુરશી", "કુર્સી", "कुर्सी"]):
                ask_q_en = "How many chairs do you need (for example 2, 4, or 6 chairs), and do you prefer armchairs or standard dining chairs? 🪑"
                ask_q_hi = "आपको कितनी कुर्सियां चाहिए (जैसे 2, 4, या 6 कुर्सियां), और क्या आप आर्मचेयर पसंद करेंगे या नॉर्मल डाइनिंग चेयर? 🪑"
                ask_q_gu = "તમારે કેટલી ખુરશીઓની જરૂર છે (જેમ કે 2, 4, કે 6 ખુરશી), અને તમે હાથા વાળી (armchair) કે સામાન્ય ડાઇનિંગ ખુરશી પસંદ કરશો? 🪑"
            elif any(k in p_lower for k in ["dining", "table", "ટેબલ", "मेज"]):
                ask_q_en = "Are you looking for a 4-seater, 6-seater, or 8-seater dining set? 🪑"
                ask_q_hi = "आप कितने सीटर का डाइनिंग सेट बनवाना चाहते हैं (जैसे 4-सीटर, 6-सीटर, या 8-सीटर)? 🪑"
                ask_q_gu = "તમે કેટલા સીટરનું ડાઇનિંગ સેટ બનાવવા માંગો છો (જેમ કે 4-સીટર, 6-સીટર, કે 8-સીટર)? 🪑"
            elif any(k in p_lower for k in ["bed", "palang", "પલંગ", "पलंग"]):
                ask_q_en = "Are you looking for a Queen Size (approx 5x6.5 ft) or King Size (approx 6x6.5 ft)? 🛏️"
                ask_q_hi = "आप क्वीन साइज़ (लगभग 5x6.5 फीट) या किंग साइज़ (लगभग 6x6.5 फीट) बनवाना चाहते हैं? 🛏️"
                ask_q_gu = "તમે ક્વીન સાઇઝ (આશરે 5x6.5 ફૂટ) કે કિંગ સાઇઝ (આશરે 6x6.5 ફૂટ) બનાવવા માંગો છો? 🛏️"
            elif any(k in p_lower for k in ["door", "darwaza", "दरवाजा", "દરવાજો"]):
                ask_q_en = "What is the approximate size of your door frame (standard is usually 7x3 ft or 7x3.5 ft)? 🚪"
                ask_q_hi = "दरवाज़े की चौखट का अंदाज़न साइज़ क्या है (आमतौर पर 7x3 फीट या 7x3.5 फीट)? 🚪"
                ask_q_gu = "દરવાજાની ચોખટનું અંદાજિત માપ શું છે (સામાન્ય રીતે 7x3 ફૂટ કે 7x3.5 ફૂટ)? 🚪"
            elif any(k in p_lower for k in ["mandir", "temple", "મંદિર", "मंदिर"]):
                ask_q_en = "What approximate height and width do you have in mind for your mandir? 🪔"
                ask_q_hi = "मंदिर के लिए अंदाज़न कितनी ऊंचाई और चौड़ाई की जगह है? 🪔"
                ask_q_gu = "મંદિર માટે તમારી પાસે અંદાજિત કેટલી ઊંચાઈ અને પહોળાઈની જગ્યા છે? 🪔"
            else:
                ask_q_en = "What is the approximate size of your wall or space (for example, 6x4 ft or 8x6 ft)? 📐"
                ask_q_hi = "कमरे या दीवार का अंदाज़न साइज़ क्या है (जैसे 6x4 फीट या 8x6 फीट)? 📐"
                ask_q_gu = "તમારી દીવાલ અથવા જગ્યાનું અંદાજિત માપ શું છે (જેમ કે 6x4 ફૂટ કે 8x6 ફૂટ)? 📐"

            is_solid_wood = any(k in p_lower for k in [
                "sofa", "couch", "dining", "table", "chair", "chairs", "bed", "palang", "mandir", "temple", "door",
                "સોફા", "ડાઇનિંગ", "ટેબલ", "પલંગ", "મંદિર", "દરવાજો",
                "सोफा", "डाइनिंग", "मेज", "पलंग", "मंदिर", "दरवाजा"
            ])
            if lang == "gu":
                name_suffix = f", {name_title}" if first_name else ""
                mat_str = "અમે સીઝન્ડ સાગવાન/શીશમ લાકડું અને ઉત્કૃષ્ટ કારીગરી વાપરીએ છીએ." if is_solid_wood else "અમે 18mm IS 710 વોટરપ્રૂફ મરીન પ્લાય અને હેટીચ જર્મન ફિટિંગ્સ વાપરીએ છીએ."
                conf_note_gu = f"\n\n*(નોંધ: તમારી મુલાકાત *{session.appointment_slot}* માટે પહેલેથી જ નક્કી છે, એટલે અમારી ટીમ આના માટે પણ જગ્યાનું માપ અને મટિરિયલ સેમ્પલ્સ સાથે લાવશે! 📐🪵)*" if session.appointment_status == "confirmed" else ""
                return (
                    f"નમસ્તે{name_suffix}! તમારી *{p_name}* બિલકુલ બનાવી આપીશું. 🪵\n\n"
                    f"અમારો અંદાજિત ભાવ {price_est} ની આસપાસ રહે છે, અને વર્કશોપમાં {timeline_est} માં તૈયાર થઈ જાય છે. {mat_str}\n\n"
                    f"{ask_q_gu}{conf_note_gu}"
                )
            elif lang == "hi":
                name_suffix = f", {name_title}" if first_name else ""
                mat_str = "हम सीजन्ड सागवान/शीशम लकड़ी और बेहतरीन कारीगरी इस्तेमाल करते हैं।" if is_solid_wood else "हम 18mm IS 710 वाटरप्रूफ मरीन प्लाई और हेटिच जर्मन फिटिंग्स इस्तेमाल करते हैं।"
                conf_note_hi = f"\n\n*(नोट: आपकी विज़िट पहले से ही *{session.appointment_slot}* के लिए तय है, इसलिए हमारी टीम इसके लिए भी जगह का सटीक नाप और मटेरियल सैंपल साथ ले आएगी! 📐🪵)*" if session.appointment_status == "confirmed" else ""
                return (
                    f"नमस्ते{name_suffix}! आपकी *{p_name}* बिल्कुल बना देंगे। 🪵\n\n"
                    f"हमारा अंदाज़न बजट {price_est} आता है, और वर्कशॉप में {timeline_est} में तैयार हो जाता है। {mat_str}\n\n"
                    f"{ask_q_hi}{conf_note_hi}"
                )
            name_suffix = f", {first_name} ji" if first_name else " ji"
            mat_str = "We use seasoned solid Teak/Sheesham timber and handcrafted mortise & tenon joinery." if is_solid_wood else "We use 18mm IS 710 waterproof marine ply with Hettich German soft-close fittings."
            conf_note_en = f"\n\n*(Note: Since your home visit is already confirmed for *{session.appointment_slot}*, our team will also inspect this space and bring physical finish samples with us! 📐🪵)*" if session.appointment_status == "confirmed" else ""
            return (
                f"Namaste{name_suffix}! We can certainly make your *{p_name}*. 🪵\n\n"
                f"Our approximate budget comes to around {price_est}, and it takes about {timeline_est}. {mat_str}\n\n"
                f"{ask_q_en}{conf_note_en}"
            )

        # 8. Material inquiry
        if any(w in text_lower for w in ["teak", "sheesham", "ply", "laminate", "material", "wood", "difference", "લાકડું", "સાગવાન", "લાકડા", "लकड़ी", "सागवान"]):
            if lang == "gu":
                name_suffix = f", {name_title}" if first_name else ""
                return (
                    f"ઉત્તમ સવાલ{name_suffix}! સાચું લાકડું પસંદ કરવું એ જ સારા ફર્નિચરનું રહસ્ય છે: 🪵\n\n"
                    f"- *સાગવાન (Teak)*: કુદરતી તેલ વાળું, ઊધઈ સામે ઉચ્ચ કુદરતી પ્રતિકાર, આજીવન ચાલતા ફર્નિચર અને દરવાજા માટે શ્રેષ્ઠ.\n"
                    f"- *શીશમ (Rosewood)*: વજનદાર, મજબૂત અને ડ્યુઅલ-ટોન કુદરતી રેસા વાળું. ડાઇનિંગ ટેબલ અને સોફા માટે શ્રેષ્ઠ.\n"
                    f"• *IS 710 BWP મરીન પ્લાય*: બોઇલિંગ વોટરપ્રૂફ, કિચન અને કબાટ માટે શ્રેષ્ઠ, 1mm મેટ/એક્રેલિક ફિનિશ સાથે.\n\n"
                    f"તમે કેવો લૂક પસંદ કરો છો — કુદરતી લાકડાનો કે મોર્ડન મેટ કલર? 🪵"
                )
            elif lang == "hi":
                name_suffix = f", {name_title}" if first_name else ""
                return (
                    f"बहुत अच्छा सवाल{name_suffix}! सही लकड़ी चुनना ही मजबूत फर्नीचर का राज़ है: 🪵\n\n"
                    f"- *सागवान (Teak)*: प्राकृतिक तेल से भरपूर, दीमक के प्रति अत्यधिक प्रतिरोधी, हमेशा चलने वाले फर्नीचर और दरवाजों के लिए सर्वश्रेष्ठ।\n"
                    f"- *शीशम (Rosewood)*: भारी, मजबूत और शानदार प्राकृतिक रेशों वाला। डाइनिंग और सोफा के लिए उत्तम।\n"
                    f"• *IS 710 BWP मरीन प्लाई*: बॉइलिंग वाटरप्रूफ, किचन और वार्डरोब के लिए बेस्ट, 1mm मैट/PU फिनिश के साथ।\n\n"
                    f"आप किस तरह का फिनिश पसंद करेंगे — नेचुरल वुड ग्रेन या मॉडर्न मैट? 🪵"
                )
            name_suffix = f", {first_name}" if first_name else ""
            return (
                f"Excellent question{name_suffix}! Choosing the right timber is 80% of fine woodworking: 🪵\n\n"
                f"- *Teak (Sagwan)*: High natural oil content, exceptional natural termite resistance, ideal for lifetime pieces and doors.\n"
                f"- *Sheesham*: Hard, dense, with striking dual-tone grain. Perfect for dining sets & sturdy beds.\n"
                f"- *IS 710 BWP Marine Ply*: Boiling water proof under IS 710 standards, best for kitchens & wardrobes, paired with *1mm Matte/PU finish*.\n\n"
                f"Do you have a specific finish in mind, like warm natural grains or modern matte solid colors? 🪵"
            )

        # 9. General project advice / Fallback
        if session.project_type:
            p_name = session.project_type
            if lang == "gu":
                return (
                    f"નમસ્તે {name_title}! 🙏 અમે તમારી જરૂરિયાત મુજબ *{p_name}* ઉત્તમ કારીગરીથી બનાવી આપીશું.\n\n"
                    f"અમે સીઝન્ડ સાગવાન લાકડું અને IS 710 વોટરપ્રૂફ મરીન પ્લાય સાથે જર્મન ફિટિંગ્સ વાપરીએ છીએ. સચોટ ક્વોટેશન માટે, શું તમે અંદાજિત સાઈઝ અથવા રૂમનો ફોટો શેર કરી શકો છો? 📐📸"
                )
            elif lang == "hi":
                return (
                    f"नमस्ते {name_title}! 🙏 हम आपकी पसंद के अनुसार *{p_name}* पूरी मजबूती और फिनिशिंग से बनाएंगे।\n\n"
                    f"हम सीजन्ड सागवान लकड़ी और IS 710 वाटरप्रूफ मरीन प्लाई के साथ जर्मन फिटिंग्स इस्तेमाल करते हैं। पक्के कोटेशन के लिए, क्या आप अंदाज़न साइज़ या कमरे की फोटो भेज सकते हैं? 📐📸"
                )
            return (
                f"Thank you for reaching out to Heritage Woodworks, {name_title}! 🪵\n\n"
                f"We would love to handcraft your *{p_name}*. We use seasoned timber and IS 710 waterproof marine ply with German fittings.\n\n"
                f"To share an exact quotation, what are your approximate room dimensions, or feel free to share a photo of your space here! 📐📸"
            )

        if lang == "gu":
            name_suffix = f" {name_title}" if first_name else ""
            return (
                f"નમસ્તે{name_suffix}! 🙏 હેરિટેજ વુડવર્ક્સમાં આપનું સ્વાગત છે.\n\n"
                f"અમે સીઝન્ડ સાગવાન લાકડું અને IS 710 વોટરપ્રૂફ મરીન પ્લાય સાથે જર્મન ફિટિંગ્સ વાપરીએ છીએ. દરેક ફર્નિચર 12 થી 18 કામકાજના દિવસોમાં તૈયાર થાય છે.\n\n"
                f"તમારે તમારા ઘર માટે કયું ફર્નિચર બનાવવું છે? (જેમ કે વોર્ડરોબ, મોડ્યુલર કિચન, સોફા કે ડાઇનિંગ ટેબલ) 🪵✨"
            )
        elif lang == "hi":
            name_suffix = f" {name_title}" if first_name else " जी"
            return (
                f"नमस्ते{name_suffix}! 🙏 हेरिटेज वुडवर्क्स में आपका स्वागत है।\n\n"
                f"हम सीजन्ड सागवान लकड़ी और IS 710 वाटरप्रूफ मरीन प्लाई के साथ जर्मन फिटिंग्स इस्तेमाल करते हैं। हर फर्नीचर 12 से 18 कार्य दिवसों में मजबूती से तैयार होता है।\n\n"
                f"आप अपने घर के लिए कौन सा फर्नीचर बनवाना चाहते हैं? (जैसे वार्डरोब, किचन, सोफा या डाइनिंग) 🪵✨"
            )
        name_suffix = f", {first_name}" if first_name else ""
        return (
            f"Thank you for reaching out to Heritage Woodworks{name_suffix}! 🪵\n\n"
            f"We handcraft bespoke wardrobes, modular kitchens, solid Teak/Sheesham dining tables, and architectural woodwork in 12–18 working days.\n\n"
            f"What piece are you looking to create for your home? 📐✨"
        )

    def process_message(
        self,
        sender_phone: str,
        message_text: str,
        customer_name: Optional[str] = None,
        media_info: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Process incoming customer message and return master carpenter response.

        Args:
            sender_phone: Phone number of the sender.
            message_text: Text message body.
            customer_name: Optional WhatsApp profile name.
            media_info: Optional media attachment details.

        Returns:
            Dict containing response_text, session_id, and metadata.
        """
        start_time = time.time()
        session = self.sessions.get_or_create(sender_phone, customer_name)
        session.updated_at = time.time()

        # 1. Human Handover Mode check (suppress AI auto-replies when artisan is active)
        if getattr(session, "human_handover", False):
            logger.info(f"[HANDOVER SUPPRESSED] AI auto-reply suppressed for {session.phone_number} (Master Carpenter in control)")
            return {
                "recipient_id": session.phone_number,
                "response_text": "",
                "suppressed": True,
                "source": "human_handover",
                "latency_ms": 0,
                "session": session.to_dict(),
            }

        # Append incoming message to history
        user_turn = {
            "role": "user",
            "text": message_text,
            "timestamp": time.time(),
        }
        if media_info:
            user_turn["media"] = media_info
        session.history.append(user_turn)

        # Extract metadata
        self._extract_project_metadata(session, message_text)

        # Sync state machine enquiry memory
        mem = state_machine.get_or_create(session.phone_number, session.customer_name)
        mem.project_type = session.project_type
        mem.dimensions = session.dimensions
        mem.preferred_materials = session.preferred_materials
        mem.customer_budget = session.customer_budget
        mem.human_handover = session.human_handover
        mem.locality = session.locality

        response_text = ""
        source = "domain_engine"

        # Check if live Gemini AI generation should be invoked
        use_gemini = (
            getattr(self, "gemini_configured", False)
            and bool(getattr(self, "_api_key", None))
            and not os.environ.get("PYTEST_CURRENT_TEST")
        )

        if use_gemini:
            try:
                ai_text = self._generate_gemini_response(session, message_text)
                if ai_text:
                    response_text = ai_text
                    source = f"gemini_{self._model}"
            except Exception as e:
                logger.warning(f"Gemini generation error: {e}. Falling back to domain engine.")

        # Fallback to deterministic master carpenter engine if Gemini was not used or failed
        if not response_text:
            response_text = self._generate_fallback_response(session, message_text)
            source = "master_carpenter_engine"

        # Update stage transition
        if getattr(session, "human_handover", False) or session.lead_status == "HUMAN_HANDOVER":
            session.lead_status = "HUMAN_HANDOVER"
        else:
            session.lead_status = state_machine.evaluate_transition(mem, message_text)

        # Store model response in session
        session.history.append(
            {
                "role": "model",
                "text": response_text,
                "timestamp": time.time(),
                "source": source,
            }
        )

        latency_ms = int((time.time() - start_time) * 1000)

        # Persist conversation turns and customer profile to SQLite via CRM
        if getattr(self.sessions, "persist_db", False):
            try:
                crm.get_or_create_customer(
                    phone=session.phone_number,
                    name=session.customer_name,
                    language=session.language,
                )
                crm.append_message(
                    phone=session.phone_number,
                    role="user",
                    text=message_text,
                    media_info=media_info,
                    stage=session.lead_status,
                    source="whatsapp_inbound",
                )
                crm.append_message(
                    phone=session.phone_number,
                    role="model",
                    text=response_text,
                    stage=session.lead_status,
                    source=source,
                    latency_ms=latency_ms,
                )
                crm.update_customer(
                    phone=session.phone_number,
                    name=session.customer_name,
                    language=session.language,
                    locality=session.locality,
                    lead_status=session.lead_status,
                    project_type=session.project_type,
                    dimensions=session.dimensions,
                    preferred_materials=session.preferred_materials,
                    consultation_mode=session.consultation_mode,
                    budget=session.customer_budget,
                )

                # Persist appointment if requested or confirmed
                if session.appointment_status in ("requested", "confirmed"):
                    addr = None
                    for n in session.notes:
                        if n.startswith("address:"):
                            addr = n[8:].strip()
                    appointment_engine.create_or_request_visit(
                        phone=session.phone_number,
                        slot_time=session.appointment_slot or "Saturday at 11:30 AM",
                        address=addr or session.site_address,
                        project_scope=session.project_type,
                    )
            except Exception as err:
                logger.error(f"Error syncing CRM persistence: {err}")

        result = {
            "recipient_id": session.phone_number,
            "response_text": response_text,
            "source": source,
            "latency_ms": latency_ms,
            "session": session.to_dict(),
        }

        logger.info(
            f"[AGENT RESPONSE] To: {session.phone_number} | Source: {source} | Latency: {latency_ms}ms"
        )
        return result


# Global singleton agent
carpenter_agent = CarpenterAgent(SessionStore(persist_db=True))
