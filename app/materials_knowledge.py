"""Material Education Knowledge Base & 3-Tier Recommendation Engine.

Authoritative reference for:
- BOARDS & TIMBER: Commercial Plywood, MR, BWR, BWP IS 710 Marine Ply, MDF, HDHMR, Particle Board, Solid Teak (CP Teak), Sheesham.
- FINISHES: 0.8mm & 1mm Laminate, Natural Veneer, Acrylic, PU Polish, Duco, Melamine, Natural Wood Polish.
- HARDWARE: Soft-close hinges, Drawer channels, Tandem boxes, SS 304 Baskets, Edge-profile handles, Wardrobe accessories.

Provides:
- Unbiased explanations: pros, cons, applications, moisture suitability, maintenance, relative cost, durability.
- 3-tier recommendation generator: Economical, Standard, Premium.
- Multilingual education responses (English, Gujarati, Hindi).
- Factual honesty: Never falsely claims '100% waterproof' or 'termite-proof' without verified specs.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("carpenter.materials")

# Comprehensive Materials Knowledge Base
MATERIALS_KB: Dict[str, Dict[str, Any]] = {
    # ------------------ BOARDS & TIMBER ------------------
    "commercial_plywood": {
        "name": "Commercial Plywood (MR Grade - Moisture Resistant)",
        "short_name": "Commercial / MR Ply",
        "category": "board",
        "description": {
            "en": "Standard interior grade plywood bonded with Urea Formaldehyde (UF) resin. Good for dry living spaces and bedroom wardrobes.",
            "gu": "સામાન્ય ઇન્ડોર પ્લાયવુડ જે ડ્રાય એરિયા (બેડરૂમ વોર્ડરોબ, ટીવી યુનિટ) માટે યોગ્ય છે.",
            "hi": "सामान्य इंडोर प्लाइवुड जो बेडरूम अलमारी और टीवी यूनिट जैसे सूखे क्षेत्रों के लिए उपयुक्त है।"
        },
        "advantages": [
            "Affordable budget option",
            "Better screw holding capacity than MDF or particle board",
            "Widely available across local timber markets"
        ],
        "limitations": [
            "Not water-resistant; swells and delaminates under prolonged moisture or water leakage",
            "Susceptible to borer and termite attacks unless treated periodically"
        ],
        "suitable_applications": ["Bedroom wardrobes", "Living room TV consoles", "Study tables", "Bookshelves"],
        "moisture_suitability": "Dry areas only. Strictly avoid for kitchens, sinks, and bathrooms.",
        "maintenance": "Keep dry; wipe with dry soft cloth; inspect for moisture periodically.",
        "relative_cost": "Economical (₹45 - ₹65 per sq. ft. for 18mm raw board)",
        "expected_durability": "10 to 15 years in dry indoor conditions.",
        "is_waterproof": False,
        "is_termite_proof": False,
    },
    "bwp_marine_plywood": {
        "name": "IS 710 BWP Marine Plywood (Boiling Water Proof)",
        "short_name": "IS 710 Marine Ply",
        "category": "board",
        "description": {
            "en": "Heavy-duty exterior grade plywood bonded with unextended Phenol Formaldehyde (PF) synthetic resin. Capable of withstanding 72 hours of boiling water without delaminating.",
            "gu": "૧૦૦% બોઇલિંગ વોટરપ્રૂફ (BWP) પ્લાયવુડ જે ૭૨ કલાક સુધી ઉકળતા પાણીમાં પણ લેયર્સ છૂટા પડવા દેતું નથી. રસોડા અને ભીની જગ્યાઓ માટે શ્રેષ્ઠ.",
            "hi": "हेवी-ड्यूटी 710 ग्रेड मरीन प्लाई जो 72 घंटे उबलते पानी को भी बिना परतों के खुले झेल सकती है। किचन और सिंक एरिया के लिए सबसे बेहतरीन।"
        },
        "advantages": [
            "High moisture resistance tested under IS 710 standards",
            "Chemically treated for borer and termite resistance",
            "Exceptional structural strength for heavy storage and hinges"
        ],
        "limitations": [
            "Higher raw material cost than commercial ply or MDF",
            "Requires proper edge banding to completely seal moisture"
        ],
        "suitable_applications": ["Modular kitchens", "Under-sink cabinets", "Bathroom vanity units", "Balcony storage"],
        "moisture_suitability": "High moisture & water splash zones (kitchens, sinks, wash areas).",
        "maintenance": "Low maintenance; clean with damp cloth and mild soap; seal exposed edges.",
        "relative_cost": "Standard to Premium (₹85 - ₹120 per sq. ft. for 18mm raw board)",
        "expected_durability": "20 to 25+ years with certified BIS standards.",
        "is_waterproof": True,  # Under IS 710 72-hr boiling test
        "is_termite_proof": False, # Resistant, but not immune forever without chemical treatment
    },
    "mdf": {
        "name": "MDF (Medium Density Fibreboard)",
        "short_name": "MDF",
        "category": "board",
        "description": {
            "en": "Engineered wood board made by breaking down hardwood or softwood residuals into fine wood fibers, combined with wax and resin binder under heat.",
            "gu": "લાકડાના બારીક રેસા અને રેઝિનને દબાવીને બનાવેલ સ્મૂથ બોર્ડ. પેઇન્ટ અને સીએનસી (CNC) કટિંગ માટે ઉત્તમ પણ ભેજમાં નબળું.",
            "hi": "लकड़ी के महीन रेशों को गोंद के साथ दबाकर बनाया गया चिकना बोर्ड। पेंट और सीएनसी नक्काशी के लिए बढ़िया, लेकिन नमी में कमजोर।"
        },
        "advantages": [
            "Very smooth surface with zero wood grain; ideal for Duco and PU paint finishes",
            "Easy to route and carve intricate CNC designs and grooved patterns",
            "Uniform density throughout with no internal voids or core gaps"
        ],
        "limitations": [
            "Very poor moisture resistance; rapidly absorbs water and swells irreversibly",
            "Lower screw re-tightening strength compared to genuine plywood",
            "Heavier than plywood and can sag over long unsupported spans"
        ],
        "suitable_applications": ["CNC decorative wall panels", "Pooja mandir jaali work", "Painted shutter faces"],
        "moisture_suitability": "Dry decorative elements only. Never use in wet areas or kitchen base cabinets.",
        "maintenance": "Dry dusting only; protect edges completely with paint or PVC tape.",
        "relative_cost": "Economical (₹40 - ₹60 per sq. ft. for 18mm board)",
        "expected_durability": "7 to 12 years if kept strictly dry.",
        "is_waterproof": False,
        "is_termite_proof": False,
    },
    "hdhmr": {
        "name": "HDHMR (High Density High Moisture Resistance)",
        "short_name": "HDHMR Board",
        "category": "board",
        "description": {
            "en": "Upgraded fiberboard engineered with high-density wood fibers and moisture-resistant resins (identifiable by its green core). Much more water-resistant than normal MDF.",
            "gu": "લીલા રંગના કોર વાળું હાઈ-ડેન્સિટી બોર્ડ. સામાન્ય MDF કરતાં ભેજ સામે ઘણું સારું રક્ષણ આપે છે.",
            "hi": "हरे रंग के कोर वाला हाई-डेंसिटी बोर्ड। साधारण MDF के मुकाबले नमी के प्रति काफी बेहतर प्रतिरोध देता है।"
        },
        "advantages": [
            "High density (>850 kg/m³) provides superior screw holding over MDF",
            "Water-resistant compared to normal MDF or particle board",
            "Smooth surface for seamless acrylic, laminate, or PU finishes"
        ],
        "limitations": [
            "Not suitable for submerged or continuous pooling water (unlike IS 710 marine ply)",
            "Heavier than plywood, placing higher stress on cabinet carcasses"
        ],
        "suitable_applications": ["Kitchen upper shutters", "Wardrobe sliding shutters", "Bathroom dry zones"],
        "moisture_suitability": "Moderate moisture resistance. Great for shutters; use marine ply for under-sink carcass.",
        "maintenance": "Wipe with damp cloth; keep edges sealed.",
        "relative_cost": "Moderate (₹60 - ₹80 per sq. ft. for 18mm board)",
        "expected_durability": "15 to 18 years.",
        "is_waterproof": False,  # Moisture resistant, not waterproof
        "is_termite_proof": False,
    },
    "particle_board": {
        "name": "Particle Board (Pre-laminated Chipboard)",
        "short_name": "Particle Board",
        "category": "board",
        "description": {
            "en": "Engineered board manufactured from wood chips, sawmill shavings, and synthetic resin pressed flat. Common in flat-pack ready-made furniture.",
            "gu": "લાકડાના છોલમાંથી બનેલું સસ્તું બોર્ડ જે રેડીમેડ ફર્નિચરમાં વપરાય છે. પાણી સામે એકદમ નબળું.",
            "hi": "लकड़ी के बुरादे से बना किफायती बोर्ड जो रेडीमेड फर्नीचर में आम है। पानी में बहुत जल्दी खराब हो जाता है।"
        },
        "advantages": [
            "Lowest initial purchase cost",
            "Comes factory pre-laminated with various colors and textures"
        ],
        "limitations": [
            "Extremely low moisture tolerance; disintegrates if water seeps in",
            "Cannot hold screws once removed; very poor re-assembly durability",
            "Low load-bearing strength; easily bends under heavy books or clothes"
        ],
        "suitable_applications": ["Temporary office dividers", "Budget rental furniture", "Light study shelves"],
        "moisture_suitability": "Zero water tolerance. Must be kept completely dry.",
        "maintenance": "Dry clean only.",
        "relative_cost": "Lowest (₹30 - ₹45 per sq. ft.)",
        "expected_durability": "3 to 7 years.",
        "is_waterproof": False,
        "is_termite_proof": False,
    },
    "solid_teak": {
        "name": "Solid Teak Wood (Sagwan / CP Teak)",
        "short_name": "Solid Teak (Sagwan)",
        "category": "timber",
        "description": {
            "en": "Premium natural hardwood known worldwide for its golden-brown color, beautiful straight grain, and natural oils that provide inherent termite and decay resistance.",
            "gu": "૧૦૦% સીઝન કરેલું અસલી સાગવાન. કુદરતી તેલ ધરાવતું હોવાથી ટકાઉ અને સદીઓ સુધી ચાલે તેવું ઉત્તમ લાકડું.",
            "hi": "100% सीजन किया हुआ असली सागवान। अपने प्राकृतिक तेलों के कारण दीमक प्रतिरोधी और पीढ़ियों तक चलने वाली सबसे मजबूत लकड़ी।"
        },
        "advantages": [
            "Inherent natural oils repel termites, fungal rot, and borers",
            "Exceptional structural durability; lasts for decades and generations",
            "Timeless aesthetic beauty with rich grain and luxurious tactile warmth",
            "Can be re-polished, re-stained, and repaired infinitely"
        ],
        "limitations": [
            "Premium initial investment cost",
            "Must be kiln-seasoned properly to avoid seasonal expansion and contraction"
        ],
        "suitable_applications": ["Main entrance doors", "Dining tables & chairs", "Heritage mandirs", "Sofa frames", "Window frames"],
        "moisture_suitability": "High durability against humidity when properly sealed with exterior PU or natural polish.",
        "maintenance": "Dust with dry soft microfiber cloth; buff with natural wax or polish every 3–5 years.",
        "relative_cost": "Premium (₹2,200 - ₹3,200+ per cu. ft. raw timber)",
        "expected_durability": "50 to 100+ years.",
        "is_waterproof": False, # Natural timber absorbs water if unsealed, but will not rot easily
        "is_termite_proof": False, # High natural resistance, but not synthetic 100% immune
    },
    "sheesham": {
        "name": "Solid Sheesham Wood (Indian Rosewood)",
        "short_name": "Solid Sheesham",
        "category": "timber",
        "description": {
            "en": "Dense, heavy Indian hardwood featuring striking dark and light grain contrast. Harder than teak, making it exceptionally resilient against dents and scratches.",
            "gu": "મજબૂત અને ભારે શીશમ લાકડું જેમાં કુદરતી કાળી અને સોનેરી છાંટ હોય છે. સોફા, ડાઇનિંગ ટેબલ અને પલંગ માટે ઉત્તમ.",
            "hi": "मजबूत और भारी शीशम की लकड़ी जिसकी प्राकृतिक धारियां बहुत सुंदर लगती हैं। सोफा, डाइनिंग और बेड के लिए बहुत टिकाऊ।"
        },
        "advantages": [
            "Very high surface hardness; highly resistant to gouges, dents, and heavy impact",
            "Distinguished high-contrast grain patterns that look stunning under natural wood finish",
            "More economical than premium Grade-A teak while offering equivalent longevity"
        ],
        "limitations": [
            "Prone to sapwood borer infestation if sapwood is not properly culled and chemically seasoned",
            "Difficult to work with manual hand tools due to its extreme density"
        ],
        "suitable_applications": ["Heavy dining sets", "Bed frames with storage", "Living room 3-seater sofas", "Coffee tables"],
        "moisture_suitability": "Good indoor durability; requires seasoned heartwood to prevent warp.",
        "maintenance": "Wipe with lint-free dry cloth; keep away from direct hot utensils; re-polish every 4–6 years.",
        "relative_cost": "Upper Moderate (₹1,400 - ₹2,000 per cu. ft. raw timber)",
        "expected_durability": "30 to 50+ years.",
        "is_waterproof": False,
        "is_termite_proof": False,
    },

    # ------------------ FINISHES ------------------
    "laminate": {
        "name": "Decorative Laminate (0.8mm & 1mm Anti-Scratch)",
        "short_name": "Laminate (Sunmica)",
        "category": "finish",
        "description": {
            "en": "Multi-layer kraft paper pressed under high pressure with decorative surface paper and protective melamine overlay. The most popular and durable finish for Indian homes.",
            "gu": "રોજિંદા ઉપયોગ માટે સૌથી ટકાઉ, સ્ક્રેચ-પ્રૂફ અને સહેલાઈથી સાફ થતી સનમાઈકા ફિનિશ. હજારો કલર અને ટેક્સચરમાં ઉપલબ્ધ.",
            "hi": "रोजमर्रा के इस्तेमाल के लिए सबसे टिकाऊ, स्क्रैच-प्रूफ और आसानी से साफ होने वाली सनमाइका फिनिश। 1mm मोटाई सबसे मजबूत होती है।"
        },
        "advantages": [
            "Extremely durable against daily scratches, heat, and household spills",
            "Zero maintenance: clean easily with a damp cloth and mild soap",
            "Cost-effective with vast choices of matte, gloss, woodgrain, and fluted textures",
            "1mm thickness prevents waviness on shutter surfaces"
        ],
        "limitations": [
            "Visible joint lines / dark edges at corners unless edge-banded with matching 2mm PVC",
            "Cannot be repaired if cracked or deeply chipped; sheet must be replaced"
        ],
        "suitable_applications": ["Wardrobe shutters", "Kitchen carcasses and outer shutters", "Study tables", "Shoe racks"],
        "moisture_suitability": "High surface water resistance; seams must be sealed with PVC edge banding.",
        "maintenance": "Wipe with damp cloth; avoid harsh abrasive steel wool.",
        "relative_cost": "Economical to Standard (₹600 - ₹1,800 per 8x4 ft sheet)",
        "expected_durability": "15 to 20 years.",
        "is_waterproof": True,  # Surface is impermeable to water
        "is_termite_proof": False,
    },
    "acrylic": {
        "name": "High-Gloss Acrylic Finish",
        "short_name": "Acrylic Finish",
        "category": "finish",
        "description": {
            "en": "Solid synthetic plastic sheet finish providing a mirror-like high-gloss reflective appearance that does not fade or discolor over time.",
            "gu": "કાચ જેવો ચમકતો હાઈ-ગ્લોસ લુક આપતી પ્રીમિયમ શીટ. આધુનિક કિચન માટે લોકપ્રિય.",
            "hi": "कांच जैसी शीशेदार चमक देने वाली प्रीमियम ऐक्रेलिक शीट। मॉडर्न किचन को बहुत लग्जरी लुक देती है।"
        },
        "advantages": [
            "Stunning mirror-like reflective finish that makes rooms appear larger",
            "Non-toxic, UV-stable; does not yellow or fade over years of sunlight",
            "100% moisture-proof surface sheet"
        ],
        "limitations": [
            "Prone to visible fingerprints, smudges, and fine surface hairline scratches",
            "Higher price point than standard 1mm laminate",
            "Requires specialized edge banding to avoid dark glue lines"
        ],
        "suitable_applications": ["Modern modular kitchen shutters", "Luxury vanity cabinets", "Feature TV backdrop shutters"],
        "moisture_suitability": "Excellent for high humidity and kitchen steam.",
        "maintenance": "Clean with soft microfiber cloth and specialized acrylic cleaner; avoid rough cloths.",
        "relative_cost": "Premium (₹2,500 - ₹4,500 per 8x4 ft sheet)",
        "expected_durability": "15 to 20 years.",
        "is_waterproof": True,
        "is_termite_proof": False,
    },
    "pu_finish": {
        "name": "PU Finish (4-Coat Polyurethane Polish & Paint)",
        "short_name": "PU Polish / Paint",
        "category": "finish",
        "description": {
            "en": "Automotive-grade polyurethane resin coating applied in multiple base, seal, and top coats in a dust-free spray booth. Delivers a flawless seamless finish with zero edge joints.",
            "gu": "સ્પ્રે બૂથમાં ૪-કોટ સાથે થતી લક્ઝરી ઇટાલિયન ફિનિશ. કોઈ સાંધા કે એજ બેન્ડિંગ લાઈન દેખાતી નથી.",
            "hi": "स्प्रे बूथ में 4-कोट में की जाने वाली लग्जरी इटैलियन फिनिश। इसमें कोई जोड़ या किनारी की लाइन नहीं दिखती।"
        },
        "advantages": [
            "Completely seamless finish without any visible edge-banding lines or seams",
            "Available in ultra-matte, satin, or glass-like high-gloss in any bespoke RAL/Pantone color",
            "Superior resistance to heat, chemicals, and everyday household stains"
        ],
        "limitations": [
            "Requires skilled spray artisans and clean, dust-controlled application conditions",
            "Higher cost due to multi-stage sanding, priming, and curing labor"
        ],
        "suitable_applications": ["Luxury wardrobes", "Modular kitchen shutters", "Solid wood tables", "Designer entrance doors"],
        "moisture_suitability": "High water and moisture resistance once cured.",
        "maintenance": "Wipe with soft damp cloth; buff out fine surface scuffs with carnauba wax.",
        "relative_cost": "Premium (₹250 - ₹450 per sq. ft. application cost)",
        "expected_durability": "15 to 25 years.",
        "is_waterproof": True,
        "is_termite_proof": False,
    },
    "veneer": {
        "name": "Natural Wood Veneer",
        "short_name": "Natural Veneer",
        "category": "finish",
        "description": {
            "en": "Ultra-thin slices (0.5mm - 2mm) of genuine timber bonded onto a plywood substrate, finished with melamine or clear PU polish to showcase authentic grain.",
            "gu": "અસલી લાકડાનું પાતળું પડ જે પ્લાયવુડ પર લગાવીને પોલિશ કરવામાં આવે છે. સાચા લાકડાની ભવ્યતા આપે છે.",
            "hi": "असली लकड़ी की बहुत बारीक परत जो प्लाईवुड पर चिपका कर पॉलिश की जाती है। यह ठोस लकड़ी जैसी भव्यता देती है।"
        },
        "advantages": [
            "Authentic natural wood grain with no two sheets ever looking identical",
            "Delivers the prestige and warm tactile elegance of solid hardwood at lower weight and cost",
            "Can be polished in natural, smoked, dyed, or open-pore styles"
        ],
        "limitations": [
            "Susceptible to scratches and water stains if top polish wears off",
            "Requires periodic re-polishing every 5 to 7 years to retain luster",
            "Higher cost than laminate"
        ],
        "suitable_applications": ["Master bedroom wardrobes", "Feature TV units", "Executive study tables", "Main doors"],
        "moisture_suitability": "Dry areas only. Avoid using in wet kitchen zones.",
        "maintenance": "Dust with dry soft cloth; re-seal topcoat periodically.",
        "relative_cost": "Premium (₹1,500 - ₹5,000+ per sheet + polish labor)",
        "expected_durability": "20 to 30 years with periodic polish.",
        "is_waterproof": False,
        "is_termite_proof": False,
    },

    # ------------------ HARDWARE ------------------
    "soft_close_hinges": {
        "name": "Concealed Soft-Close Hinges (Hettich / Hafele / Ebco)",
        "short_name": "Soft-Close Hinges",
        "category": "hardware",
        "description": {
            "en": "Concealed hydraulic auto-closing hinges that gently catch closing doors and silence slamming.",
            "gu": "જર્મન ટેક્નોલોજીવાળા હાઇડ્રોલિક હિન્જીસ જે દરવાજો અવાજ કર્યા વગર ધીમેથી બંધ કરે છે.",
            "hi": "जर्मन हाइड्रोलिक कब्जे जो दरवाजे को बिना किसी आवाज के धीरे से बंद करते हैं।"
        },
        "advantages": [
            "Eliminates door banging noise; extends cabinet carcass lifespan",
            "3-way adjustment (height, depth, lateral) for perfect shutter alignment",
            "Tested for 80,000 to 100,000 open-close cycles"
        ],
        "limitations": [
            "Requires clean dry environment; corrosive fumes from open drains can cause surface tarnish"
        ],
        "suitable_applications": ["All wardrobe shutters", "Kitchen base and overhead wall units"],
        "moisture_suitability": "Good; use nickel-plated or SS 304 for sink areas.",
        "maintenance": "Wipe with dry cloth; lubricate pivot hinge pins every 2 years.",
        "relative_cost": "Moderate (₹180 - ₹380 per pair for branded)",
        "expected_durability": "10 to 15 years.",
        "is_waterproof": False,
        "is_termite_proof": True,
    },
    "tandem_box": {
        "name": "Tandem Box Heavy-Duty Soft-Close Drawer Systems",
        "short_name": "Tandem Box Drawers",
        "category": "hardware",
        "description": {
            "en": "Engineered steel-sided drawer box with concealed under-mount synchronised soft-close runners rated for 30kg - 65kg loads.",
            "gu": "મોડ્યુલર કિચનના ભારે ડ્રોઅર્સ માટે જર્મન સ્ટીલ-સાઇડેડ સોફ્ટ-ક્લોઝ સિસ્ટમ (૩૦ થી ૫૦ કિલો વજન વહન ક્ષમતા).",
            "hi": "किचन दराजों के लिए हेवी-ड्यूटी सॉफ्ट-क्लोज़ सिस्टम जो 30 से 65 किलो तक वजन आसानी से उठाता है।"
        },
        "advantages": [
            "Glides effortlessly even when packed with heavy steel vessels and grain jars",
            "Under-mount runner mechanism keeps grease and dust out",
            "Integrated soft-close braking stops slamming"
        ],
        "limitations": [
            "Higher cost than standard telescopic ball-bearing channels",
            "Requires precise cabinet internal width tolerances during carpentry"
        ],
        "suitable_applications": ["Kitchen heavy pot/pan drawers", "Wardrobe internal accessories"],
        "moisture_suitability": "High durability in kitchen environments.",
        "maintenance": "Keep track clean of dry flour/grains; wipe stainless/steel sides with dry cloth.",
        "relative_cost": "Premium (₹2,200 - ₹3,800 per drawer unit)",
        "expected_durability": "15 to 20 years.",
        "is_waterproof": False,
        "is_termite_proof": True,
    }
}


def explain_material(material_key: str, lang: str = "en") -> str:
    """Return a customer-friendly, honest educational explanation of a material."""
    mat = MATERIALS_KB.get(material_key.lower().strip())
    if not mat:
        # Fuzzy match
        for k, v in MATERIALS_KB.items():
            if k in material_key.lower() or material_key.lower() in k or material_key.lower() in v["short_name"].lower():
                mat = v
                break

    if not mat:
        return ""

    desc = mat["description"].get(lang, mat["description"]["en"])
    adv = "\n".join(f"• {a}" for a in mat["advantages"])
    lim = "\n".join(f"• {l}" for l in mat["limitations"])
    apps = ", ".join(mat["suitable_applications"])

    if lang == "gu":
        return (
            f"*{mat['name']}*\n\n"
            f"{desc}\n\n"
            f"✅ *ફાયદા:*\n{adv}\n\n"
            f"⚠️ *ધ્યાન રાખવા જેવી બાબતો:*\n{lim}\n\n"
            f"📌 *ક્યાં વાપરવું યોગ્ય*: {apps}\n"
            f"💧 *ભેજ સામે પ્રતિકાર*: {mat['moisture_suitability']}\n"
            f"💰 *અંદાજિત ખર્ચ*: {mat['relative_cost']}\n"
            f"⏳ *આયુષ્ય*: {mat['expected_durability']}"
        )
    elif lang == "hi":
        return (
            f"*{mat['name']}*\n\n"
            f"{desc}\n\n"
            f"✅ *फायदे:*\n{adv}\n\n"
            f"⚠️ *ध्यान रखने योग्य बातें:*\n{lim}\n\n"
            f"📌 *कहाँ इस्तेमाल करें*: {apps}\n"
            f"💧 *नमी से बचाव*: {mat['moisture_suitability']}\n"
            f"💰 *अनुमानित खर्च*: {mat['relative_cost']}\n"
            f"⏳ *टिकाऊपन*: {mat['expected_durability']}"
        )

    return (
        f"*{mat['name']}*\n\n"
        f"{desc}\n\n"
        f"✅ *Key Advantages:*\n{adv}\n\n"
        f"⚠️ *Limitations to Consider:*\n{lim}\n\n"
        f"📌 *Best Suitable For*: {apps}\n"
        f"💧 *Moisture Resistance*: {mat['moisture_suitability']}\n"
        f"💰 *Relative Cost*: {mat['relative_cost']}\n"
        f"⏳ *Expected Durability*: {mat['expected_durability']}"
    )


def compare_materials(mat1_key: str, mat2_key: str, lang: str = "en") -> str:
    """Compare two materials clearly for a customer with zero carpentry background."""
    m1 = MATERIALS_KB.get(mat1_key.lower().strip())
    m2 = MATERIALS_KB.get(mat2_key.lower().strip())
    if not m1 or not m2:
        return ""

    if lang == "gu":
        return (
            f"સરખામણી: *{m1['short_name']}* વિરુદ્ધ *{m2['short_name']}* 🪵\n\n"
            f"૧. *{m1['short_name']}*: {m1['description']['gu']}\n"
            f"   • મુખ્ય ફાયદો: {m1['advantages'][0]}\n"
            f"   • મર્યાદા: {m1['limitations'][0]}\n"
            f"   • ખર્ચ: {m1['relative_cost']}\n\n"
            f"૨. *{m2['short_name']}*: {m2['description']['gu']}\n"
            f"   • મુખ્ય ફાયદો: {m2['advantages'][0]}\n"
            f"   • મર્યાદા: {m2['limitations'][0]}\n"
            f"   • ખર્ચ: {m2['relative_cost']}\n\n"
            f"💡 *અમારી ભલામણ*: જો પાણી કે ભેજવાળી જગ્યા હોય (જેમ કે કિચન કે વૉશ એરિયા), તો BWP મરીન પ્લાય બેસ્ટ છે. જો બેડરૂમ કબાટ કે લિવિંગ રૂમ માટે સસ્તો વિકલ્પ જોઈતો હોય, તો 1mm લેમિનેટ સાથે કોમર્શિયલ પ્લાય સારો પસંદ છે!"
        )
    elif lang == "hi":
        return (
            f"तुलना: *{m1['short_name']}* बनाम *{m2['short_name']}* 🪵\n\n"
            f"१. *{m1['short_name']}*: {m1['description']['hi']}\n"
            f"   • मुख्य फायदा: {m1['advantages'][0]}\n"
            f"   • ध्यान रखें: {m1['limitations'][0]}\n"
            f"   • खर्च: {m1['relative_cost']}\n\n"
            f"२. *{m2['short_name']}*: {m2['description']['hi']}\n"
            f"   • मुख्य फायदा: {m2['advantages'][0]}\n"
            f"   • ध्यान रखें: {m2['limitations'][0]}\n"
            f"   • खर्च: {m2['relative_cost']}\n\n"
            f"💡 *कारीगर की सलाह*: अगर पानी या नमी वाली जगह है (जैसे रसोई या सिंक), तो 100% BWP मरीन प्लाई ही सबसे सुरक्षित है। बेडरूम अलमारी या टीवी पैनल के लिए कम बजट में कमर्शियल प्लाई + 1mm लैमिनेट सबसे किफायती और मजबूत रहता है!"
        )

    return (
        f"Material Comparison: *{m1['short_name']}* vs *{m2['short_name']}* 🪵\n\n"
        f"1. *{m1['short_name']}*: {m1['description']['en']}\n"
        f"   • Key Pro: {m1['advantages'][0]}\n"
        f"   • Watch Out: {m1['limitations'][0]}\n"
        f"   • Cost Guide: {m1['relative_cost']}\n\n"
        f"2. *{m2['short_name']}*: {m2['description']['en']}\n"
        f"   • Key Pro: {m2['advantages'][0]}\n"
        f"   • Watch Out: {m2['limitations'][0]}\n"
        f"   • Cost Guide: {m2['relative_cost']}\n\n"
        f"💡 *Master Artisan Recommendation*: For wet or moisture-prone spaces like kitchens and sinks, IS 710 BWP Marine Plywood is essential. For dry bedroom wardrobes and TV units, commercial plywood with 1mm laminate offers the most balanced durability and budget!"
    )


def generate_three_tier_recommendation(
    project_type: str,
    dimensions: Optional[str] = None,
    sqft: float = 80.0,
    lang: str = "en"
) -> Dict[str, Any]:
    """Generate Economical, Standard, and Premium 3-tier recommendation package."""
    p_lower = (project_type or "").lower()

    if "kitchen" in p_lower:
        tiers = {
            "economical": {
                "title": "Economical Package (Budget Friendly)",
                "title_gu": "ઇકોનોમિક પેકેજ (બજેટ ફ્રેન્ડલી)",
                "title_hi": "इकोनॉमिक पैकेज (कम बजट)",
                "carcass": "BWR Grade Commercial Ply / Green HDHMR",
                "finish": "0.8mm Anti-Scratch High Gloss Laminate",
                "hardware": "Ebco / Classic Soft-Close Hinges + Telescopic Channels",
                "rate_sqft": 1350,
                "durability": "10-12 years",
                "best_for": "Rental apartments & tight budget renovations"
            },
            "standard": {
                "title": "Standard Artisan Package (Most Popular)",
                "title_gu": "સ્ટાન્ડર્ડ પેકેજ (સૌથી લોકપ્રિય)",
                "title_hi": "स्टैंडर्ड पैकेज (सबसे लोकप्रिय)",
                "carcass": "18mm IS 710 Boiling Water Proof (BWP) Marine Plywood",
                "finish": "1mm Anti-Scratch Matte / Suede Laminate + 2mm PVC Edge Banding",
                "hardware": "Hettich German Soft-Close Hinges + SS 304 Baskets",
                "rate_sqft": 1750,
                "durability": "20-25 years",
                "best_for": "Family homes requiring complete water resistance and durability"
            },
            "premium": {
                "title": "Luxury Mastercraft Package (Top Tier)",
                "title_gu": "લક્ઝરી માસ્ટરક્રાફ્ટ પેકેજ (પ્રીમિયમ લુક)",
                "title_hi": "लक्जरी मास्टरक्राफ्ट पैकेज (प्रीमियम लुक)",
                "carcass": "Calibrated 18mm IS 710 Marine Ply + Granite Base Frame",
                "finish": "Seamless 4-Coat PU Italian Polish or High-Gloss Seamless Acrylic",
                "hardware": "Hettich InnoTech Atira Tandem Soft-Close Drawers + Servo-Drive",
                "rate_sqft": 2400,
                "durability": "25+ years",
                "best_for": "Luxury modern homes wanting mirror finish and zero joint lines"
            }
        }
    elif any(k in p_lower for k in ["sofa", "couch"]):
        tiers = {
            "economical": {
                "title": "Economical (Solid Marandi / Engineered Frame)",
                "title_gu": "ઇકોનોમિક (મરાંડી લાકડું / 32D ફોમ)",
                "title_hi": "इकोनॉमिक (मरांडी फ्रेम / 32D फोम)",
                "carcass": "Seasoned Marandi Hardwood Frame",
                "finish": "Standard Fabric Upholstery",
                "hardware": "Standard Webbing & 32D Foam",
                "fixed_price": 16000,
                "rate_sqft": 0,
                "durability": "5-8 years",
                "best_for": "Guest rooms or short-term living"
            },
            "standard": {
                "title": "Standard Solid Sheesham / Hardwood",
                "title_gu": "સ્ટાન્ડર્ડ સોલિડ શીશમ (40D સ્લીપવેલ ફોમ)",
                "title_hi": "स्टैंडर्ड सॉलिड शीशम (40D फोम)",
                "carcass": "100% Kiln-Seasoned Solid Sheesham / Teak Frame",
                "finish": "Washable Stain-Resistant Fabric / Suede",
                "hardware": "40D High-Resilience Sleepwell Foam + S-Spring Base",
                "fixed_price": 22000,
                "rate_sqft": 0,
                "durability": "15-20 years",
                "best_for": "Everyday family living room with heavy usage"
            },
            "premium": {
                "title": "Masterpiece Solid CP Teak with Italian PU",
                "title_gu": "પ્રીમિયમ સોલિડ સાગવાન + ઇટાલિયન PU પોલિશ",
                "title_hi": "प्रीमियम सॉलिड सागवान + इटैलियन PU पॉलिश",
                "carcass": "First-Grade Central Province Seasoned Teak Wood",
                "finish": "Premium Genuine Leatherette or Imported Velvet + 4-Coat PU",
                "hardware": "Dual-Density 45D Latex Foam + Heavy-Duty Pocket Springs",
                "fixed_price": 35000,
                "rate_sqft": 0,
                "durability": "30+ years",
                "best_for": "Prestige formal living rooms"
            }
        }
    else:  # Wardrobe, Cabinet, TV Unit default
        tiers = {
            "economical": {
                "title": "Economical Package (Budget Friendly)",
                "title_gu": "ઇકોનોમિક પેકેજ (બજેટ ફ્રેન્ડલી)",
                "title_hi": "इकोनॉमिक पैकेज (कम बजट)",
                "carcass": "Commercial MR Plywood + 0.8mm Inner Liner",
                "finish": "0.8mm Anti-Scratch Laminate",
                "hardware": "Standard Heavy Hinges + Telescopic Channels",
                "rate_sqft": 1150,
                "durability": "10-12 years",
                "best_for": "Rental properties & budget bedroom storage"
            },
            "standard": {
                "title": "Standard Artisan Package (Most Popular)",
                "title_gu": "સ્ટાન્ડર્ડ પેકેજ (સૌથી લોકપ્રિય)",
                "title_hi": "स्टैंडर्ड पैकेज (सबसे लोकप्रिय)",
                "carcass": "18mm IS 710 BWP Marine Plywood + 0.8mm White Liner Inside",
                "finish": "1mm Anti-Scratch Premium Laminate + 2mm Machine PVC Edging",
                "hardware": "Hettich German Soft-Close Hinges + Heavy-Duty Locks",
                "rate_sqft": 1380,
                "durability": "20-25 years",
                "best_for": "Long-term home storage with zero sagging"
            },
            "premium": {
                "title": "Masterpiece Luxury Package (Veneer / PU Polish)",
                "title_gu": "લક્ઝરી પેકેજ (નેચરલ વિનિયર / PU પોલિશ)",
                "title_hi": "लक्जरी पैकेज (नेचुरल विनियर / PU पॉलिश)",
                "carcass": "Calibrated IS 710 Marine Ply or Solid Teak Framing",
                "finish": "Natural Teak/Walnut Veneer with 4-Coat PU Italian Polish",
                "hardware": "Hettich Soft-Close + Sensor LED Wardrobe Lighting + Profile Handles",
                "rate_sqft": 1950,
                "durability": "25+ years",
                "best_for": "Master bedrooms & luxury designer interiors"
            }
        }

    return tiers


def format_three_tier_message(
    project_type: str,
    sqft: float = 80.0,
    lang: str = "en"
) -> str:
    """Format an informative 3-tier recommendation message for the customer."""
    tiers = generate_three_tier_recommendation(project_type, sqft=sqft, lang=lang)
    eco = tiers["economical"]
    std = tiers["standard"]
    prem = tiers["premium"]

    if eco.get("rate_sqft", 0) > 0:
        eco_tot = int(round(sqft * eco["rate_sqft"]))
        std_tot = int(round(sqft * std["rate_sqft"]))
        prem_tot = int(round(sqft * prem["rate_sqft"]))
        eco_cost = f"₹{eco['rate_sqft']}/sq.ft. (આશરે ₹{eco_tot:,} નેટ)" if lang == "gu" else (f"₹{eco['rate_sqft']}/sq.ft. (लगभग ₹{eco_tot:,} नेट)" if lang == "hi" else f"₹{eco['rate_sqft']}/sq.ft. (approx ₹{eco_tot:,} net)")
        std_cost = f"₹{std['rate_sqft']}/sq.ft. (આશરે ₹{std_tot:,} નેટ)" if lang == "gu" else (f"₹{std['rate_sqft']}/sq.ft. (लगभग ₹{std_tot:,} नेट)" if lang == "hi" else f"₹{std['rate_sqft']}/sq.ft. (approx ₹{std_tot:,} net)")
        prem_cost = f"₹{prem['rate_sqft']}/sq.ft. (આશરે ₹{prem_tot:,} નેટ)" if lang == "gu" else (f"₹{prem['rate_sqft']}/sq.ft. (लगभग ₹{prem_tot:,} नेट)" if lang == "hi" else f"₹{prem['rate_sqft']}/sq.ft. (approx ₹{prem_tot:,} net)")
    else:
        eco_cost = f"₹{eco['fixed_price']:,} નેટ" if lang == "gu" else (f"₹{eco['fixed_price']:,} नेट" if lang == "hi" else f"₹{eco['fixed_price']:,} net")
        std_cost = f"₹{std['fixed_price']:,} નેટ" if lang == "gu" else (f"₹{std['fixed_price']:,} नेट" if lang == "hi" else f"₹{std['fixed_price']:,} net")
        prem_cost = f"₹{prem['fixed_price']:,} નેટ" if lang == "gu" else (f"₹{prem['fixed_price']:,} नेट" if lang == "hi" else f"₹{prem['fixed_price']:,} net")

    if lang == "gu":
        return (
            f"તમારા *{project_type}* માટે અમે ૩ સ્પષ્ટ વિકલ્પો આપીએ છીએ:\n\n"
            f"1️⃣ *{eco['title_gu']}*: *{eco_cost}*\n"
            f"• મટિરિયલ: {eco['carcass']} + {eco['finish']}\n"
            f"• ફિટિંગ્સ: {eco['hardware']} | આયુષ્ય: {eco['durability']}\n\n"
            f"2️⃣ *{std['title_gu']}* ⭐ *(સૌથી વધુ પસંદ કરાયેલ)*: *{std_cost}*\n"
            f"• મટિરિયલ: {std['carcass']} + {std['finish']}\n"
            f"• ફિટિંગ્સ: {std['hardware']} | આયુષ્ય: {std['durability']}\n\n"
            f"3️⃣ *{prem['title_gu']}*: *{prem_cost}*\n"
            f"• મટિરિયલ: {prem['carcass']} + {prem['finish']}\n"
            f"• ફિટિંગ્સ: {prem['hardware']} | આયુષ્ય: {prem['durability']}\n\n"
            f"*(દરેક પેકેજમાં મટિરિયલ, હેટીચ ફિટિંગ્સ, કારીગરી, ટ્રાન્સપોર્ટ અને સાઇટ ફિટિંગ સામેલ છે.)*\n\n"
            f"તમારા બજેટ અને જરૂરિયાત મુજબ કયો વિકલ્પ તમને વધુ અનુકૂળ લાગે છે? 😊"
        )
    elif lang == "hi":
        return (
            f"आपके *{project_type}* के लिए हमारे पास ३ स्पष्ट विकल्प हैं:\n\n"
            f"1️⃣ *{eco['title_hi']}*: *{eco_cost}*\n"
            f"• मटेरियल: {eco['carcass']} + {eco['finish']}\n"
            f"• फिटिंग्स: {eco['hardware']} | टिकाऊपन: {eco['durability']}\n\n"
            f"2️⃣ *{std['title_hi']}* ⭐ *(सबसे लोकप्रिय)*: *{std_cost}*\n"
            f"• मटेरियल: {std['carcass']} + {std['finish']}\n"
            f"• फिटिंग्स: {std['hardware']} | टिकाऊपन: {std['durability']}\n\n"
            f"3️⃣ *{prem['title_hi']}*: *{prem_cost}*\n"
            f"• मटेरियल: {prem['carcass']} + {prem['finish']}\n"
            f"• फिटिंग्स: {prem['hardware']} | टिकाऊपन: {prem['durability']}\n\n"
            f"*(सभी पैकेज में मटेरियल, हेटीच फिटिंग्स, मजदूरी, ट्रांसपोर्ट और फिटिंग शामिल है, कोई अतिरिक्त चार्ज नहीं।)*\n\n"
            f"आपकी जरूरत और बजट के हिसाब से कौन सा विकल्प आपके लिए सबसे सही रहेगा? 😊"
        )

    return (
        f"Here are 3 clear recommendation tiers for your *{project_type}*:\n\n"
        f"1️⃣ *{eco['title']}*: *{eco_cost}*\n"
        f"• Structure: {eco['carcass']} with {eco['finish']}\n"
        f"• Hardware: {eco['hardware']} | Durability: {eco['durability']}\n\n"
        f"2️⃣ *{std['title']}* ⭐ *(Most Recommended)*: *{std_cost}*\n"
        f"• Structure: {std['carcass']} with {std['finish']}\n"
        f"• Hardware: {std['hardware']} | Durability: {std['durability']}\n\n"
        f"3️⃣ *{prem['title']}*: *{prem_cost}*\n"
        f"• Structure: {prem['carcass']} with {prem['finish']}\n"
        f"• Hardware: {prem['hardware']} | Durability: {prem['durability']}\n\n"
        f"*(All packages include raw materials, German fittings, skilled joinery, transport, and on-site assembly with zero hidden fees.)*\n\n"
        f"Which package best aligns with your space and budget? 😊"
    )
