import json
import openai
import hashlib
import re
from google.cloud import vision
from google.oauth2 import service_account
import io
import os

openai_client = openai.OpenAI(
    api_key=os.getenv("OPENAI_API_KEY")
)

def load_google_credentials():
    credentials_json = os.getenv("GOOGLE_APPLICATION_CREDENTIALS_JSON")
    if credentials_json:
        return service_account.Credentials.from_service_account_info(json.loads(credentials_json))

    credentials_file = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
    if credentials_file:
        return service_account.Credentials.from_service_account_file(credentials_file)

    return None


credentials = load_google_credentials()

PRODUCTS = [
    "Men Spray (пролонгатор)",
    "Презерватив SOFT CLASSIC",
    "Презерватив SOFT EXTRA",
    "Презерватив SOFT INVISIBLE",
    "Love Parfum Pheromones №03 жен.",
    "Love Parfum Pheromones №07 муж.",
    "Love Parfum Pheromones №31 муж.",
    "Love Parfum Pheromones №37 жен.",
    "Love Parfum Pheromones №67 муж.",
    "Love Parfum Pheromones №79 жен.",
    "SOFT Полка",
    "Лубрикант SOFT ALOE 80 ml",
    "Лубрикант SOFT ANANAS 80ml",
    "Лубрикант SOFT BANAN 80ml",
    "Лубрикант SOFT CHERRY 80ml",
    "Лубрикант SOFT CLASSIC 80ml",
    "Лубрикант SOFT COCONUT 80ml",
    "Лубрикант SOFT MANGO 80ml",
    "Лубрикант SOFT STRAWBERRY 80ml",
    "Лубрикант SOFT TUTTI FRUTTI 80 ml",
    "Лубрикант SOFT VANILLA 80 ml",
    "Лубрикант SOFT VIRGIN 80 ml",
    "Лубрикант SOFT WARMING 80ml"
]
SYNONYMS = {
    "презерватив": ["prezervativ", "prezervative", "презер", "през", "презерват"],
    "лубрикант": ["lubrikant", "гель-смазка", "gel-smazka", "гель", "смазка", "смазки", "гель для", "интим гель"],
    "парфюм": ["духи", "аромат", "парфюмерия", "pheromones"],
    "спрей": ["spray", "спреи", "спрэй", "пролонгатор"],
}


def extract_text_google_vision(image_path):
    client = vision.ImageAnnotatorClient(credentials=credentials) if credentials else vision.ImageAnnotatorClient()
    with io.open(image_path, 'rb') as image_file:
        content = image_file.read()
    image = vision.Image(content=content)
    response = client.text_detection(image=image)
    texts = response.text_annotations

    # ✅ PRINT the raw detected text
    if texts:
        print("🧾 Extracted text from image:")
        print(texts[0].description)
    else:
        print("⚠️ No text found in image.")

    return texts[0].description if texts else ""


def analyze_with_openai(receipt_text, PRODUCTS, SYNONYMS):
    prompt = f"""
You are a precise data extractor for fiscal receipts. Read the text below and return a **strictly valid JSON** object following these exact rules:

---

🛍 PRODUCT MATCHING RULES:
- Match items that appear **exactly** in the PRODUCTS list or **clearly correspond** to a synonym in the SYNONYMS table.
- Only include products that are clearly from the **SOFT brand** or **Pheromones series**.
- Do **not guess** a product match unless there is a clear link based on synonyms.
- If a product is not confidently matched, exclude it.

🧾 PRICE EXTRACTION:
- Carefully interpret price lines.
- Normalize European-style prices:  
  - `"98 000,00"` → `98000`  
  - `"1 x 98 000,00"` → multiply quantity (e.g., `1 x 98 000,00` = 98000)
- Return each product’s `price` as an integer in UZS — **no decimals, no extra zeros**.
- The final `total_sum` must be the exact sum of all matched product prices only.

🧾 FISKAL CODE:
- Extract `fiskal` only if:
  - It is clearly labeled with terms like `"FISKAL"`, `"Fiskal belgi"`, `"Чек №"`, `"FISCAL"`, ФП, or starts Ф and always 12 didgitetc.
  - It is a numeric value with 12 difit value if you see 12 digit value with probabily of 70 percent being fiskal you can take it .
- Ignore and exclude barcodes, `MXIK`, `SHT KOD`, or unrelated numbers.
- If no valid fiskal code is found, omit the field completely.

⏰ DATE & TIME:
- Extract the receipt’s printing datetime using patterns like `Sana`, `Date`, etc.
- Format it exactly as: `"YYYY-MM-DD HH:MM"`  
  (If minutes or hours are missing or unclear, fill with `"00"`)

📦 TYPE:
- Always include `"type"` field:
  - `1` if any matched products are found
  - `0` if none matched

🧮 FINAL STRUCTURE:
Return strictly this JSON format — no markdown, no commentary, no wrapping, just the object:

{{
  "matched_products": [
    {{
      "name": "Matched Product Name",
      "price": 17000,
      "fiskal": 123456789012  
    }}
    // more products if any
  ],
  "total_sum": 34000,
  "type": 1,
  "time_of_text_printed": "2025-07-31 14:35"
}}

---

PRODUCTS = {PRODUCTS}

SYNONYMS = {SYNONYMS}

---

Here is the receipt text:
{receipt_text}
"""


    response = openai_client.responses.create(
        model="gpt-4o-mini",
        instructions='You extract receipt items and return a JSON response.',
        input=prompt,
    )
    return response.output_text


def analyze_recipe_with_openai(recipe_text):
    prompt = f"""
You are a medical recipe analyzer. Your task is to determine if the provided text from a recipe contains any medications from the "SOFT" (or "СОФТ") brand.

---

📋 RULES:
1. Look for any mention of "SOFT" or "СОФТ" in relation to medications or products.
2. The text might be extracted from a handwritten recipe, so consider possible OCR errors (e.g., "5OFT", "C0ФT", "SOF T").
3. If you find a clear mention of "SOFT" or "СОФТ", return a JSON object with "approved": true.
4. If there is NO mention of these products, return "approved": false.

---

🧮 FINAL STRUCTURE:
Return strictly this JSON format — no markdown, no commentary, no wrapping, just the object:

{{
  "approved": true,
  "found_products": ["SOFT medication name"]
}}

---

Here is the recipe text:
{recipe_text}
"""

    response = openai_client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": "You are a helpful assistant that extracts information from medical recipes."},
            {"role": "user", "content": prompt}
        ],
        response_format={"type": "json_object"}
    )
    return response.choices[0].message.content


def extract_document_text_google_vision(image_path):
    """Extracted text using document_text_detection which is optimized for handwriting and dense text."""
    client = vision.ImageAnnotatorClient(credentials=credentials)
    with io.open(image_path, 'rb') as image_file:
        content = image_file.read()
    image = vision.Image(content=content)
    response = client.document_text_detection(image=image)
    
    if response.full_text_annotation:
        print("🧾 Extracted document text from image:")
        print(response.full_text_annotation.text)
        return response.full_text_annotation.text
    else:
        print("⚠️ No document text found in image.")
        return ""


def generate_text_hash(text):
    """Normalizes text and generates a SHA-256 hash."""
    if not text:
        return None
    # Normalize: lowercase, remove non-alphanumeric characters
    normalized = re.sub(r'\W+', '', text.lower())
    return hashlib.sha256(normalized.encode('utf-8')).hexdigest()


def process_recipe(image_path):
    text = extract_document_text_google_vision(image_path)
    if not text:
        return False, "No text found", None
    
    result_json = analyze_recipe_with_openai(text)
    try:
        data = json.loads(result_json)
        approved = data.get("approved", False)
        return approved, data, text
    except Exception as e:
        print(f"❌ Error parsing recipe analysis result: {e}")
        return False, {"error": str(e)}, text



def parse_type(json_text):
    try:
        data = json.loads(json_text)
        return data.get("type", 0)
    except Exception as e:
        print("Error parsing type:", e)
        return 0

def parse_comments(json_text):
    try:
        data = json.loads(json_text)
        return data.get("time_of_text_printed", "")
    except Exception as e:
        print("Error parsing comments:", e)
        return ""

def parse_total_sum(json_text):
    try:
        data = json.loads(json_text)
        return data.get("total_sum", 0)
    except Exception as e:
        print("Error parsing total sum:", e)
        return 0

def parse_products(json_text):
    try:
        data = json.loads(json_text)
        return data.get("matched_products", [])
    except Exception as e:
        print("Error parsing product list:", e)
        return []


def process_check_and_get_total(image_path, PRODUCTS, SYNONYMS):
    text = extract_text_google_vision(image_path)
    result = analyze_with_openai(text,PRODUCTS, SYNONYMS)
    total_sum = parse_total_sum(result)
    type_ = parse_type(result)
    comments = parse_comments(result)
    print(result)
    fiskal = None
    try:
        data = json.loads(result)

        # ✅ Option 1: Try getting fiskal from products
        for product in data.get("matched_products", []):
            if product.get("fiskal"):
                fiskal = product["fiskal"]
                break

        # ✅ Option 2: Try getting fiskal directly from root if needed
        if not fiskal:
            fiskal = data.get("fiskal")

        if not fiskal:
            print("⚠️ Fiskal not found in receipt JSON.")
    except Exception as e:
        print("❌ Error extracting fiskal:", e)

    return result, total_sum, fiskal, type_, comments
