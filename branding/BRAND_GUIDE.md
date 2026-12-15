# Sently AI Brand Guide

**Sently AI** (by **Sently AI Labs**, formerly *Sentinel-AI*) is an electoral information integrity and human-in-the-loop observer platform built for the **#AI4Elections Hackathon** (Track 1: Claim Triage, Multilingual Semantic Clustering & RAG, Content Provenance, and Synthetic Media Screening).

---

## Logo Files

We provide SVG master files for light, dark, and UI surfaces:

### **branding/sently-ai-logo-white.svg**
- White verification lens + sky-blue outer halo + green checkmark (`#4ade80`)
- Transparent background
- **Use on:** Dark navy/slate backgrounds, website header, slide decks

### **branding/sently-ai-logo-navy.svg**
- White verification lens + sky-blue outer halo + green checkmark (`#4ade80`)
- Navy rounded badge background (`#1e293b`)
- **Use on:** Light backgrounds, social media avatars, GitHub organization icon, print

### **app/static/sently-logo.svg & app/static/favicon.svg**
- `app/static/sently-logo.svg`: Navy lens (`#1e293b`) + sky-blue checkmark (`#0ea5e9`) for light surfaces
- `app/static/favicon.svg`: Compact high-contrast navy badge for browser tabs

---

## Converting SVG to PNG

### **Option 1: Online (Free, No Software Needed)**

1. Go to **https://svgopenjsc.appspot.com/** or **https://www.zamzar.com/convert/svg-to-png/**
2. Upload `branding/sently-ai-logo-white.svg` or `branding/sently-ai-logo-navy.svg`
3. Export PNG at the target size:
   - Twitter / X Profile: `400x400px`
   - Instagram Profile: `1080x1080px`
   - LinkedIn Profile: `1200x1500px`
   - Favicon / App Icon: `512x512px`

### **Option 2: Using Figma**

1. Import `branding/sently-ai-logo-white.svg` or `branding/sently-ai-logo-navy.svg`
2. Select the frame and export as PNG at `@1x`, `@2x`, or `@4x`

### **Option 3: Command Line (ImageMagick)**

```bash
# Convert SVG to PNG at 1024x1024
convert -density 300 branding/sently-ai-logo-white.svg -resize 1024x1024 sently-ai-logo-1024.png
```

---

## Social Media & Repository Setup

### **Twitter / X**
- **Profile Picture:** Use `branding/sently-ai-logo-navy.svg` → export `400x400px` PNG
- **Header Image:** Use `branding/sently-ai-logo-navy.svg` → export `1500x500px`
- **Bio:** `"Real-Time Electoral Misinformation Monitor & Provenance Platform | Built by Sently AI Labs for #AI4Elections"`

### **Instagram**
- **Profile Picture:** Use `branding/sently-ai-logo-navy.svg` → export `1080x1080px` PNG
- **Bio:** `"Sently AI | Monitoring election rumors in 5 Nigerian languages #AI4Elections #ElectionIntegrity"`

### **LinkedIn**
- **Company Profile Picture:** Use `branding/sently-ai-logo-navy.svg` → export `1200x1500px`
- **Banner:** Logo + tagline: `"Trustworthy Electoral Intelligence | Human-in-the-Loop | NDPA 2023 Compliant"`

### **GitHub & Container Registry**
- **Repository:** `Victorbjay/sentinel-ai` (live GitHub slug)
- **Container Image:** `ghcr.io/victorbjay/sentinel-ai`
- **Azure Deployment:** `rg-ai4elections-team-Sently` / `sentinel-ai-app`
- **Repository Badge:** Use `branding/sently-ai-logo-white.svg` in README
- **Organization Icon:** Use `branding/sently-ai-logo-navy.svg` → export `512x512px`

---

## Brand Colors

| Element | Hex Color | RGB | Usage |
|---------|-----------|-----|-------|
| **Navy (Primary)** | `#1e293b` | `30, 41, 59` | Header, logo background, headings |
| **Accent (Sky Blue)** | `#0ea5e9` | `14, 165, 233` | Interactive controls, focus rings, halo |
| **Verification (Green)** | `#4ade80` / `#059669` | `74, 222, 128` / `5, 150, 105` | Checkmark, verified status states |
| **Caution (Amber)** | `#d97706` | `217, 119, 6` | Pending human review, abstention notices |
| **Critical (Red)** | `#dc2626` | `220, 38, 38` | Threat alerts, debunked claims |
| **Cream (Background)** | `#f8fafc` | `248, 250, 252` | Observer console canvas |

---

## Logo Usage Rules

- **DO:** Maintain transparent background (`sently-ai-logo-white.svg`) or navy background (`sently-ai-logo-navy.svg`), use on contrasting surfaces, scale proportionally, and keep minimum `100px` width for web display.
- **DON'T:** Rotate or skew the mark, alter brand palette tokens (except high-contrast accessibility overrides), remove the verification checkmark, or place the navy badge on a dark navy surface without contrast separation.

---

## Quick Export Sizes

| Use Case | Size | Format |
|----------|------|--------|
| Favicon (browser tab) | `512x512px` | SVG / PNG |
| Social Profile | `1024x1024px` | PNG |
| Social Banner | `1500x600px` | PNG |
| Twitter Header | `1500x500px` | PNG |
| Print (badge / flyer) | `2000x2000px` | PNG @ 300dpi |
| Website Header | `1024x768px` | PNG or SVG |

---

## Support

- **Master Logo Files:** `branding/sently-ai-logo-white.svg`, `branding/sently-ai-logo-navy.svg`, `app/static/sently-logo.svg`, `app/static/favicon.svg`
- **Maintainer:** **Sently AI Labs** (`Victorbjay/sentinel-ai`)

---

**Sently AI: Monitor Election Rumors. Verify with Official Facts. Empower Observers.**
