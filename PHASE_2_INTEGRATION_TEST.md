# Phase 2 Integration Test Plan

## Prerequisites
1. Backend server running on `localhost:8000`
2. Frontend dev server running on `localhost:5173`
3. At least one matter exists in the database

## Test Scenarios

### 1. Navigate to Documents Tab
- [ ] Open any case workspace (e.g., `/cases/mat_001`)
- [ ] Click "Documents & Pleadings" tab
- [ ] Verify upload button is visible
- [ ] Verify empty state shows if no documents

### 2. Upload PDF Document
- [ ] Click "Upload Document" button
- [ ] Select a PDF file (< 20MB)
- [ ] Verify upload progress bar appears
- [ ] Verify document appears in sidebar after upload
- [ ] Verify status pill shows "✓ Ready" or "📷 OCR"

### 3. Upload DOCX Document
- [ ] Upload a .docx file
- [ ] Verify it appears in the list
- [ ] Verify file type badge shows "DOCX"

### 4. Upload Image (PNG/JPG)
- [ ] Upload a .png or .jpg file
- [ ] Verify OCR badge appears if Tesseract is available
- [ ] Verify status reflects OCR processing

### 5. View Extracted Text
- [ ] Click on an uploaded document in the sidebar
- [ ] Verify extracted text loads in the right pane
- [ ] Verify "Copy Text" button works
- [ ] Verify AI summary appears if available

### 6. Error Handling
- [ ] Try uploading unsupported file type (.txt, .exe)
- [ ] Verify error message displays
- [ ] Try uploading file > 20MB (if size limit enforced)
- [ ] Verify 413 error handling

### 7. Cross-Matter Isolation
- [ ] Upload document to Matter A
- [ ] Navigate to Matter B
- [ ] Verify Matter A's documents don't appear in Matter B

### 8. UI States
- [ ] Verify loading spinner during text fetch
- [ ] Verify "No documents uploaded yet" empty state
- [ ] Verify "Select a document..." placeholder when none selected
- [ ] Verify upload progress updates during long uploads

## Expected Backend API Calls

```
POST /api/v1/matters/{matterId}/documents/upload
  → Returns: DocumentUploadResponse with extracted_text, ocr_applied, upload_status

GET /api/v1/matters/{matterId}/documents
  → Returns: Array of DocumentListItem

GET /api/v1/documents/{documentId}/text
  → Returns: DocumentTextResponse with full extracted_text and summary
```

## Browser Console Checks
- [ ] No JavaScript errors
- [ ] API calls return 2xx status codes
- [ ] FormData multipart upload headers correct

## Styling Verification
- [ ] Upload button styled consistently with app theme
- [ ] Progress bar animates smoothly
- [ ] Document list items highlight on hover
- [ ] Selected document has distinct visual state
- [ ] Status pills use consistent color coding
