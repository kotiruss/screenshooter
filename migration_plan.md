# Migration Plan: EasyOCR to RapidOCR

- [x] Step 1: Update requirements.txt (replace easyocr with rapidocr_onnxruntime)
- [x] Step 2: Refactor overlay/ocr_engine.py to use RapidOCR
- [x] Step 3: Update overlay/ocr_action.py (error messages, instructions, logging)
- [x] Step 4: Verify application startup, warmup, and OCR recognition functionality
- [ ] Step 5: Make git commit of changes
