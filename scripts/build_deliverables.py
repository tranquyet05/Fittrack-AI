"""Build English report and offline HTML presentation from implemented project evidence."""

import html
import json
from pathlib import Path
from common import ROOT
from docx import Document
from docx.shared import Inches, Pt, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from PIL import Image, ImageDraw, ImageFont

OUT = ROOT / "docs"
OUT.mkdir(exist_ok=True)
diagram = Image.new("RGB", (1300, 280), "white")
draw = ImageDraw.Draw(diagram)
font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 25)
for j, (label, sub) in enumerate(
    [
        ("Browser", "Camera / upload"),
        ("Flask + Vision", "Pose / validation"),
        ("Regression", "Weight / BMI"),
        ("SQLite", "Save / history"),
    ]
):
    x = 10 + j * 325
    draw.rounded_rectangle(
        (x, 55, x + 275, 200), radius=12, fill="#eaf0e4", outline="#225b46", width=3
    )
    draw.text((x + 15, 80), label, font=font, fill="#192b27")
    draw.text((x + 15, 130), sub, font=font, fill="#192b27")
    if j < 3:
        draw.line((x + 277, 125, x + 317, 125), fill="#225b46", width=4)
        draw.polygon([(x + 317, 125), (x + 305, 117), (x + 305, 133)], fill="#225b46")
diagram.save(OUT / "architecture.png")
chapters = [
    (
        "Problem, objectives and approved scope",
        [
            (
                "FitTrack AI implements topic 09, Development of Body Weight Estimation "
                "Software Using Images and Anthropometric Data, for the Programming with"
                " Python module IIT3241. The intended user is an adult who wants a local"
                " record of estimated body measurements and a place to organise exercise"
                " and meal plans. Python performs the image processing, numerical "
                "inference, BMI calculation, input validation and persistence. The "
                "browser provides camera capture and an interactive Vietnamese "
                "interface."
            ),
            (
                "The defining workflow accepts a photograph and anthropometric "
                "measurements, estimates weight, displays the result and saves it for "
                "later retrieval. A second workflow stores a fitness profile and creates"
                " editable seven-day plans through a language-model provider or clearly "
                "labelled sample content. The local profile avoids introducing account "
                "administration into this project. The application binds to the loopback"
                " address and is intended for an individual demonstration on the same "
                "computer."
            ),
            (
                "The delivered weight model is an engineering demonstration trained on "
                "synthetic records. No measured human dataset was supplied, so the "
                "project cannot claim real weight accuracy, population validity or "
                "reference-object height accuracy. This boundary affects the "
                "topic-specific empirical requirement. The code and evaluation procedure"
                " are ready for real data, but that requirement remains pending "
                "collection and testing. The sample vendor pose image only tests the "
                "detector and software integration."
            ),
            (
                "The examination specifies a report with at least ten content pages and "
                "a reproducible ZIP. Its assessment sheet assigns one point to each of "
                "ten criteria. Neither supplied PDF includes a separate Word formatting "
                "template. This report therefore uses a conventional academic structure."
                " Student identity remains a placeholder. The student must confirm topic"
                " registration, approved scope and any separately issued school template"
                " before final submission. Additional features cannot compensate for "
                "missing empirical evidence."
            ),
        ],
    ),
    (
        "Functional and non-functional requirements",
        [
            (
                "The image workflow accepts a JPEG or PNG from a file picker or a single"
                " camera frame. The user previews the image, enters waist circumference "
                "and selects measured height or reference-object calibration. Processing"
                " returns weight in kilograms, height in centimetres with its source, "
                "estimated BMI, elapsed processing time and model provenance. Saving is "
                "an explicit action after review. History supports a partial analysis "
                "identifier and date bounds. An analysis identifier is a UUID and "
                "duplicate saves of the same pending analysis remain idempotent."
            ),
            (
                "The calibration workflow requires the known height of a vertical object"
                " beside the subject and in the same plane. The user marks the object "
                "top and bottom, then the crown and floor contact. All four points must "
                "remain visible for confirmation. Resetting the annotations allows "
                "corrections. Without reliable reference geometry, the user supplies "
                "measured height. The application does not infer absolute height from a "
                "single uncalibrated pose."
            ),
            (
                "The profile records goal, experience, sessions per week, session "
                "duration, equipment, dietary preferences and foods to avoid. The "
                "measurement-sharing checkbox starts disabled. Enabling it permits the "
                "backend to include the most recent saved analysis in the next AI "
                "request. Generated workout and meal plans must contain seven ordered "
                "days. Users edit the daily content before saving and can inspect stored"
                " plans with the profile snapshot and origin."
            ),
            (
                "Non-functional requirements include understandable Vietnamese errors, a"
                " responsive layout, dependency versions and reproducible installation. "
                "Images remain in memory during normal application processing. The "
                "backend limits request size and image dimensions, rejects unsupported "
                "formats and non-finite numbers, and uses parameterised SQL. The system "
                "is a local educational application rather than a multi-user medical "
                "service. Physical webcam permissions and live provider behaviour "
                "require manual verification on the demonstration machine."
            ),
        ],
    ),
    (
        "Architecture and data flow",
        [
            (
                "The browser sends multipart image data and measurements to Flask. "
                "app.py coordinates validation and the processing order. "
                "fittrack/vision.py decodes and normalises the image, checks pose "
                "landmarks and extracts a numerical image feature. fittrack/model.py "
                "loads compatible JSON regression parameters and calculates weight and "
                "BMI. fittrack/storage.py owns the SQLite schema and connection "
                "lifecycle. fittrack/assistant.py validates profiles and plans and "
                "communicates with the language-model endpoint."
            ),
            (
                "The browser handles preview and annotation in a canvas. It displays "
                "pose points and selected skeletal connections after successful "
                "analysis. Camera tracks stop when the user leaves the analysis page, "
                "hides the page or explicitly stops the stream. The browser scales "
                "calibration clicks from displayed coordinates into the working image "
                "pixel coordinate system. Both sides apply EXIF orientation and a "
                "maximum long edge of 1600 pixels to align annotation coordinates with "
                "analysis."
            ),
            (
                "Flask keeps a signed pending result in the local session cookie. The "
                "save endpoint takes this server-issued payload rather than accepting "
                "arbitrary weight or BMI fields from the browser. SQLite stores the "
                "result only when requested. Generated plan drafts keep their origin and"
                " profile snapshot in the signed session. The final save validates "
                "editable day content and uses the stored origin. This prevents a sample"
                " plan from becoming an AI-labelled result merely by changing a "
                "submitted source field."
            ),
            (
                "Training and evaluation run outside the web request path. "
                "scripts/train.py writes portable JSON coefficients, while "
                "scripts/evaluate.py fits the baseline and combined configurations on "
                "the same training partition and exports their held-out predictions. The"
                " application never needs a true weight label during ordinary "
                "prediction. Figure 1 describes the modules and exchanges; the paths "
                "correspond directly to the submitted files."
            ),
        ],
    ),
    (
        "SQLite schema and persistence",
        [
            (
                "The database contains analyses, profile and plans. Analyses uses a text"
                " UUID primary key, a UTC ISO timestamp and a JSON payload. The payload "
                "contains height, height source, waist, shoulder ratio, predicted "
                "weight, estimated BMI, processing time, demo flag and model version. "
                "The image and full landmark coordinates are not persisted. Storing a "
                "compact result keeps the historical calculation interpretable while "
                "avoiding permanent retention of photographs."
            ),
            (
                "The profile table has one integer identifier constrained to 1 and a "
                "JSON payload. Replacing the single record updates the current local "
                "profile. Plans has an integer primary key, creation timestamp, a kind "
                "constrained to workout or meal and a JSON payload. Each saved plan "
                "embeds its origin and the profile used to generate it. A snapshot is "
                "intentional: changing the current profile must not silently change the "
                "meaning of an old recommendation."
            ),
            (
                "JSON payloads simplify a small local project but move detailed field "
                "constraints into Python validators. SQL still constrains primary keys "
                "and allowed plan kinds. Each operation uses placeholders for "
                "user-controlled parameters. The history query combines an identifier "
                "substring with timestamp bounds and orders newest first. Date filters "
                "use UTC, while the interface renders a local timestamp. The current "
                "history endpoint limits the response to 500 records."
            ),
            (
                "A custom SQLite connection context commits or rolls back through the "
                "standard connection implementation and then closes the handle. An early"
                " test exposed Windows file locking when a connection context committed "
                "but did not close; the implementation now closes explicitly. Restart "
                "testing creates a new Flask application against the same database and "
                "verifies the saved UUID and plan records. The instance directory "
                "initialises automatically and stays outside the submission ZIP."
            ),
        ],
    ),
    (
        "Image processing and feature extraction",
        [
            (
                "The decoder first checks that input bytes exist and do not exceed 8 MB."
                " Pillow identifies JPEG or PNG, rejects excessive pixel counts, applies"
                " EXIF orientation and converts to RGB. A thumbnail operation limits the"
                " long edge to 1600 pixels. Images with a dimension below 160 pixels "
                "fail with an actionable message. Corrupt files fail before the model "
                "receives any numerical input."
            ),
            (
                "The pinned MediaPipe 0.10.21 package supplies the legacy Pose solution "
                "used by this implementation. The detector runs in static-image mode "
                "with model complexity 1. The code checks visibility of the nose, "
                "shoulders, hips, ankles, heels and foot indices, together with whether "
                "these points lie inside a small image margin. Poor leg visibility "
                "produces a request to recapture the full body. A minimum apparent span "
                "rejects a subject who is too small in the frame."
            ),
            (
                "The image feature is shoulder_ratio. Its numerator is the Euclidean "
                "distance between shoulder landmarks 11 and 12 in working-image pixels. "
                "Its denominator is the vertical span from the nose to the lowest heel "
                "or foot-index point. Dividing two lengths makes the ratio dimensionless"
                " and reduces sensitivity to image scale. This denominator is a "
                "consistent apparent span for modelling, not an estimate of true "
                "stature. The combined regression actually receives this extracted "
                "feature as its third input."
            ),
            (
                "The required capture conditions remain essential: one person, upright, "
                "frontal, fully visible, with little occlusion and a nearly vertical "
                "camera. Pose visibility cannot prove that all these conditions hold. "
                "The single-pose detector cannot count people, and a detectable unusual "
                "stance can pass the current checks. The vendor fixture demonstrates "
                "that the detector and processing code run, not that the fixture "
                "satisfies the recommended anthropometric capture protocol. Real "
                "evaluation must use controlled captures and record rejected cases."
            ),
        ],
    ),
    (
        "Height calibration and BMI calculation",
        [
            (
                "Absolute height requires scale information. The reference workflow uses"
                " four manually confirmed endpoints. Let B be the Euclidean distance "
                "between crown and floor contact in pixels, R the distance between the "
                "reference endpoints in pixels, and C the known reference height in "
                "centimetres. The application computes height_cm = B / R × C. It checks "
                "that all coordinates fall inside the image and refuses short reference "
                "or body segments that make annotation unstable."
            ),
            (
                "For a geometric test, a body segment of 340 pixels and a reference "
                "segment of 200 pixels with a 100 cm reference produce 170 cm. This is "
                "an exact check of the arithmetic and coordinate-validation rules. It "
                "does not measure real photographic accuracy. Camera pitch, a reference "
                "at a different depth, an uncertain crown location, floor mismatch or a "
                "tilted object can bias the result. The interface instructs the user to "
                "keep the camera straight and the object coplanar with the subject."
            ),
            (
                "The manual-height branch supports a measured value between 120 and 230 "
                "cm. Its result carries the source label “Chiều cao nhập thủ công”. The "
                "calibration branch uses “Ước lượng từ ảnh có vật mốc”. When manual "
                "height is missing and calibration is unavailable, prediction fails "
                "rather than inventing a scale. The result record preserves the selected"
                " source for later interpretation."
            ),
            (
                "BMI uses weight_kg divided by the square of height in metres. With 70 "
                "kg and 175 cm, the result is approximately 22.857142857 kg/m². The test"
                " checks that conversion and exponentiation explicitly. In ordinary "
                "operation weight is predicted, so the interface labels BMI as an "
                "estimate. No diagnostic category is assigned by this demonstration. "
                "Height error enters the denominator squared, making accurate height "
                "input especially important. Display rounding occurs after inference and"
                " BMI calculation."
            ),
        ],
    ),
    (
        "Regression model and training procedure",
        [
            (
                "The combined model is an ordinary linear regression fitted with "
                "scikit-learn. Its feature order is height_cm, waist_cm, shoulder_ratio,"
                " with units cm, cm and ratio. The training script exports the three "
                "coefficients and intercept as JSON rather than a serialised executable "
                "object. The inference function evaluates their dot product with the "
                "feature vector, adds the intercept, and checks that the resulting "
                "weight is finite and inside the supported output range of 25 to 250 kg."
            ),
            (
                "The model file also stores schema version, model version, the exact "
                "scikit-learn version, feature names, units, demonstration status, "
                "training row count and participant identifiers for both partitions. "
                "Inference refuses missing or incompatible metadata and rejects "
                "synthetic models when DEMO_MODE=0. These checks prevent silent feature "
                "reordering and accidental use of the demonstration model as a real "
                "model. They do not establish statistical validity of a model whose "
                "schema happens to match."
            ),
            (
                "The engineering fixture contains 80 synthetic rows and 40 synthetic "
                "participant identifiers. A fixed random generator creates height, waist"
                " and shoulder ratio, then constructs a synthetic weight from a known "
                "formula with added noise. These records contain no real people and no "
                "photographs. Their only purpose is to exercise training, model loading "
                "and evaluation reproducibly. Synthetic feature values must never be "
                "described as image measurements from a human cohort."
            ),
            (
                "Real-data training reads each permitted image path from the CSV and "
                "recomputes shoulder_ratio through the same vision function used in the "
                "application. The script checks numerical domains and participant "
                "identifiers, then splits groups with GroupShuffleSplit, a 25 percent "
                "test fraction and seed 42. Only training rows fit the exported model. "
                "All photographs belonging to a participant remain on one side of the "
                "split. A minimum of five participant IDs permits execution but is far "
                "too little to justify broad claims of generalisation."
            ),
        ],
    ),
    (
        "Evaluation design and observed technical results",
        [
            (
                "The evaluation script compares a two-feature anthropometric baseline "
                "with the three-feature combined model. Both configurations use "
                "identical participant groups and held-out rows. The prediction table "
                "records participant ID, row index, true weight label and both "
                "predictions. Mean absolute error is the average absolute difference "
                "between predicted and reference weight, reported in kilograms. The "
                "evaluation uses measured height_cm as input unless the separately "
                "reported calibrated-height pipeline is available."
            ),
            (
                "The executed synthetic run contains 60 training rows from 30 synthetic "
                "IDs and 20 test rows from 10 different synthetic IDs. Participant "
                "overlap is zero. The measurements-only model produced a synthetic MAE "
                "of 1.9089515584 kg and the combined model produced 1.6284748177 kg. "
                "These values are outputs of the engineering fixture, not human "
                "experimental results. The synthetic generator includes the image ratio "
                "in its target formula, so the observed comparison cannot demonstrate "
                "that photographs improve real weight estimation."
            ),
            (
                "For rows with reference height annotations and true stature, "
                "evaluate.py calculates calibrated height and reports MAE in centimetres"
                " on the held-out subset. It also substitutes calibrated height into the"
                " combined model and reports the resulting weight MAE separately. The "
                "current fixture has no such annotations, so both outputs explicitly say"
                " NOT RUN and the height MAE is null. No zero-error result or invented "
                "participant measurement fills this gap."
            ),
            (
                "To complete the empirical requirement, collect a documented sample of "
                "consenting adults with controlled photographs, measured height, waist "
                "and reference weight. Record the scale and tape procedure, units, "
                "permitted use and participant grouping. Keep rejected captures and "
                "reasons in the collection log. Run training and evaluation without the "
                "synthetic flag, inspect per-sample errors and document the size and "
                "limitations of the cohort. A single split is a reproducible starting "
                "point; a larger study should examine stability across groups before "
                "making practical claims."
            ),
        ],
    ),
    (
        "AI assistant and editable planning",
        [
            (
                "The assistant uses a backend HTTP request to a configurable provider "
                "with a Chat Completions-compatible endpoint. Configuration comes from "
                "AI_API_KEY, AI_BASE_URL and AI_MODEL. The example key is empty and the "
                "model name is only a configurable example. The project has not verified"
                " account-specific availability. Missing-key, timeout, HTTP failure and "
                "malformed-response paths show understandable messages. No browser asset"
                " contains the secret key."
            ),
            (
                "The system prompt requests Vietnamese fitness guidance for adults and "
                "asks for clarification when important information is missing. It "
                "directs symptom, injury and disease questions toward an appropriate "
                "professional and avoids diagnosis or prescriptions. These prompt "
                "instructions are a practical behaviour constraint, not a guarantee "
                "about every provider response. Chat is currently single-turn: each "
                "question uses the stored profile and optional saved measurement, "
                "without a persistent multi-turn conversation."
            ),
            (
                "For a plan request, the backend requests JSON with kind and seven day "
                "entries. Validation requires days numbered 1 through 7, bounded "
                "duration and non-empty text items. Workout prompts ask for exercises, "
                "sets, repetitions and rest days. Meal prompts use preferences and foods"
                " to avoid. The interface exposes each day for editing, then saves the "
                "reviewed plan with its origin and profile snapshot. Validation "
                "guarantees structure, while users must still check whether the content "
                "respects their circumstances and restrictions."
            ),
            (
                "Sample plans exercise these same editing and saving controls when no "
                "provider key exists. A sample menu is a layout for the user to "
                "complete, not a diet recommendation derived from every profile field. "
                "The source label remains sample after editing. Automated tests simulate"
                " provider output to check backend parsing and saving and simulate "
                "timeout and HTTP failure. A successful mock test is reported separately"
                " from live provider integration, which remains unverified until a real "
                "key is configured."
            ),
        ],
    ),
    (
        "User interface and operation guide",
        [
            (
                "The Vietnamese interface uses a persistent navigation area for body "
                "analysis, history, workouts, meals and the AI assistant. A dark "
                "graphite palette with lime accents, consistent SVG icons, clear form "
                "labels and unit-bearing results support the fitness workspace. The "
                "overview displays only saved local data, while a three-step indicator "
                "connects image preparation, measurement entry and result review. The "
                "analysis page gives the photograph most of the working area, with "
                "capture conditions and measurement fields alongside it. A banner states"
                " the demonstration model status before the user begins. The responsive "
                "layout stacks the analysis panels on narrow displays."
            ),
            (
                "Start on the analysis page, open the camera or choose a permitted "
                "image, and review the preview. Enter waist and a reliable height "
                "source. If selecting reference calibration, mark the four endpoints in "
                "the displayed order and reset them if uncertain. Press the analysis "
                "button and wait for the processing state. On success, review the pose "
                "overlay, numerical estimates and provenance. Save only after review, "
                "then use the history page to find the identifier or date range."
            ),
            (
                "For planning, first save the profile in the AI section. Check whether "
                "measurements should be shared with the provider. Choose a generated or "
                "sample proposal in the workout or meal section. Edit the daily text and"
                " duration, then press the save control. Saved plans show the origin and"
                " profile at creation, allowing the user to distinguish an earlier "
                "profile from current preferences. No action silently converts a sample "
                "recommendation into a verified AI response."
            ),
            (
                "The submitted screenshots come from the running application through "
                "Edge automation. Figure 2 shows the starting screen. Figure 3 isolates "
                "the numerical result from a real detector run with the demonstration "
                "regressor; it deliberately excludes the downloaded vendor photo. Figure"
                " 4 shows history. Further evidence includes saved sample planning, "
                "missing-key feedback and the mobile layout. Screenshots establish "
                "implemented screens and workflow observations, while the separate test "
                "log records assertions and outcomes."
            ),
        ],
    ),
    (
        "Testing, reproducibility and release checks",
        [
            (
                "Twelve integration test methods passed in the final automated run. "
                "Cases cover a decodable vendor image through the actual MediaPipe "
                "model, corrupt image bytes, a blank image with missing landmarks, "
                "non-finite waist and missing height, calibration arithmetic and invalid"
                " points, BMI conversion, missing or incompatible models, missing AI "
                "configuration, simulated provider errors, simulated AI-plan "
                "persistence, sample/profile persistence and cross-site request token "
                "enforcement. The tests use temporary databases and recreate the "
                "application to check persistence."
            ),
            (
                "Browser checks exercised upload, image processing, result display, save"
                " and history retrieval. They also edited and saved a sample workout, "
                "checked the missing-key message and inspected a 390-pixel-wide layout. "
                "No JavaScript page error occurred, and the narrow layout did not "
                "overflow horizontally. The technical vendor image is downloaded only "
                "for local verification and is absent from the ZIP. Its availability and"
                " use as a detector fixture do not establish consent for redistribution,"
                " so the package supplies a fetch script instead."
            ),
            (
                "Physical webcam capture, the real permission-denial prompt, live "
                "language-model output and measured-human MAE remain NOT RUN. The "
                "checklist in TEST_CASES.md gives inputs, expected and observed results "
                "and explains these remaining cases. The missing real cohort is a "
                "material limitation of the submitted demonstration. The student should "
                "complete these observations before claiming a full real-world "
                "evaluation or presenting live AI behaviour as tested."
            ),
            (
                "Installation uses Python 3.12 and the frozen dependency file. SQLite "
                "initialises automatically, and the application launches with python "
                "app.py on the loopback address. Packaging includes source, "
                "configuration example, permitted synthetic resources, documentation and"
                " evidence. It excludes the virtual environment, instance database, "
                "generated session key, API configuration and downloaded photo. The "
                "archive is extracted into a separate workspace folder for import, "
                "launch and result-store checks. Release evidence states what was "
                "actually checked rather than treating successful ZIP creation as "
                "sufficient."
            ),
        ],
    ),
    (
        "Limitations, future work and references",
        [
            (
                "The immediate next step is empirical data collection. The current "
                "linear regressor has never been validated against measured human "
                "weights, so its visible estimates serve engineering demonstration only."
                " A real dataset should cover the intended adult population, record "
                "acquisition conditions and document consent. Grouped evaluation should "
                "report sample count, participant count, weight MAE, individual "
                "prediction errors and calibrated-height MAE where labels exist. "
                "Generalisation across clothing, body shape and camera conditions "
                "requires additional study."
            ),
            (
                "Vision improvements could add multiple-person detection, explicit "
                "frontal-pose checks, better segmentation and an uncertainty estimate. "
                "The current apparent shoulder feature can change with rotation and "
                "unusual stance. Calibration could offer draggable point editing and "
                "repeated markings to quantify annotation variation. The single local "
                "profile and JSON payload schema keep this version small; a future "
                "multi-user deployment would require authentication, access control, "
                "migrations, a production server and a different threat model."
            ),
            (
                "AI improvements should include live provider regression checks, "
                "multi-turn context handling and stronger semantic validation of "
                "generated plans. Structural JSON validation alone cannot prove suitable"
                " exercise progression or allergen exclusion. The present application "
                "deliberately asks the user to review and edit output. Before the oral "
                "demonstration, the student should configure a real provider, record "
                "observed behaviour and retain clearly labelled samples as an offline "
                "fallback."
            ),
            (
                "Project sources: the supplied examination PDF, common requirements and "
                "catalogue entry 09; PointsToStudents.pdf, assessment criteria 1–10; "
                "promt python.txt, the authorised implementation brief. Library "
                "references: Flask documentation, https://flask.palletsprojects.com/; "
                "MediaPipe repository and Pose documentation, "
                "https://github.com/google-ai-edge/mediapipe and "
                "https://ai.google.dev/edge/mediapipe/solutions/pose; scikit-learn "
                "GroupShuffleSplit and LinearRegression documentation, "
                "https://scikit-learn.org/; Pillow documentation, "
                "https://pillow.readthedocs.io/; SQLite documentation, "
                "https://sqlite.org/docs.html. The code uses MediaPipe legacy solutions "
                "from the pinned package rather than claiming the newer Tasks API. The "
                "synthetic dataset is generated by this project and carries no "
                "human-data provenance. The local detector fixture originates at "
                "https://storage.googleapis.com/mediapipe-assets/pose.jpg and is not "
                "redistributed."
            ),
        ],
    ),
]

doc = Document()
sec = doc.sections[0]
sec.page_width = Inches(8.5)
sec.page_height = Inches(11)
sec.top_margin = sec.bottom_margin = sec.left_margin = sec.right_margin = Inches(1)
for name in ["Normal", "Title", "Heading 1", "Heading 2", "Caption"]:
    style = doc.styles[name]
    style.font.name = "Times New Roman"
    style.font.color.rgb = RGBColor(0, 0, 0)
    fonts = style.element.get_or_add_rPr().rFonts
    for attr in ["asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"]:
        fonts.attrib.pop(qn("w:" + attr), None)
    for border in style.element.xpath("./w:pPr/w:pBdr"):
        border.getparent().remove(border)
doc.styles["Normal"].font.size = Pt(12)
doc.styles["Normal"].paragraph_format.line_spacing = 1.1
doc.styles["Normal"].paragraph_format.space_after = Pt(6)
doc.styles["Title"].font.size = Pt(18)
doc.styles["Heading 1"].font.size = Pt(15)
footer = sec.footer.paragraphs[0]
footer.alignment = 1
field = OxmlElement("w:fldSimple")
field.set(qn("w:instr"), "PAGE")
footer._p.append(field)
doc.add_paragraph("EAST ASIA UNIVERSITY", style="Title")
doc.add_paragraph(
    "Programming with Python (IIT3241)\nFinal project, topic 09\nAcademic year 2026–2027"
)
doc.add_paragraph("FitTrack AI", style="Title")
doc.add_paragraph(
    "Development of Body Weight Estimation Software Using Images and Anthropometric Data"
)
doc.add_paragraph(
    "Student: [StudentName]\nStudent ID: [StudentID]\nSubmission date: 1 December 2026"
)
doc.add_paragraph(
    (
        "Engineering demonstration with synthetic weight data. Real participant "
        "evaluation and live AI verification remain pending."
    )
)
doc.add_page_break()
doc.add_heading("Contents", 0)
for i, (title, _) in enumerate(chapters, 1):
    doc.add_paragraph(f"{i}. {title}")
doc.add_paragraph(
    (
        "Content chapters begin on the following page. Cover and contents do not count "
        "toward the required content-page minimum."
    )
)
for i, (title, paras) in enumerate(chapters, 1):
    doc.add_page_break()
    doc.add_heading(f"{i}. {title}", 1)
    for para in paras:
        doc.add_paragraph(para)
    if i == 3:
        doc.add_picture(str(OUT / "architecture.png"), width=Inches(6.4))
        doc.add_paragraph(
            "Figure 1. Implemented architecture and processing flow.", style="Caption"
        )
    if i == 4:
        t = doc.add_table(rows=0, cols=3)
        t.style = "Table Grid"
        for row in [
            ("Table", "Identifier", "Stored content"),
            ("analyses", "UUID text", "UTC timestamp, result JSON"),
            ("profile", "INTEGER = 1", "Current profile JSON"),
            ("plans", "Auto integer", "UTC, kind, plan/profile JSON"),
        ]:
            for c, v in zip(t.add_row().cells, row):
                c.text = v
        doc.add_paragraph(
            "Table 1. SQLite entities. Profile snapshots inside plans preserve historical context.",
            style="Caption",
        )
    if i == 10:
        doc.add_picture(str(ROOT / "evidence/02_result.png"), width=Inches(6.3))
        doc.add_paragraph(
            (
                "Figure 3. Observed demo prediction after actual pose processing. The "
                "fixture has no reference weight."
            ),
            style="Caption",
        )
doc.add_page_break()
doc.add_heading("Appendix A. Application screenshots", 1)
for name, caption in [
    ("01_analysis.png", "Figure 2. Running analysis page with capture guidance."),
    ("03_history.png", "Figure 4. Retrieved analysis from SQLite."),
    ("04_plan.png", "Figure 5. Edited sample workout saved with its origin."),
    ("05_ai_missing.png", "Figure 6. Missing provider key feedback."),
]:
    doc.add_picture(str(ROOT / "evidence" / name), width=Inches(6.2))
    doc.add_paragraph(caption, style="Caption")
    doc.add_page_break()
doc.add_heading("Appendix B. Reproduction and evidence map", 1)
doc.add_paragraph(
    (
        "Install: py -3.12 -m venv .venv; then .venv\\Scripts\\python -m pip install -r "
        "requirements-lock.txt. Launch: .venv\\Scripts\\python app.py. Open "
        "http://127.0.0.1:5000. Database initialises automatically in instance/. See "
        "README for the ensurepip fallback."
    )
)
doc.add_paragraph(
    (
        "Tests: scripts/fetch_pose_fixture.py, then scripts/check_flows.py. Training: "
        "scripts/train.py --csv data/synthetic.csv --synthetic. Evaluation: "
        "scripts/evaluate.py --csv data/synthetic.csv --synthetic --out "
        "evidence/synthetic. Omit --synthetic only with a measured and permitted real "
        "dataset."
    )
)
doc.add_paragraph(
    (
        "Evidence map: criteria 1–2 → report chapters 1–3; criterion 3 → chapter 4 and "
        "persistence tests; criterion 4 → modules and requirements-lock.txt; criterion 5"
        " → screenshots; criteria 6–8 → analysis/history and chapters 5–9; criterion 9 →"
        " TEST_CASES.md and test_run.txt; criterion 10 → slides.html and ORAL_DEMO.md. "
        "Real empirical topic evidence remains pending."
    )
)
doc.save(OUT / "FitTrack_Report.docx")
(OUT / "report_source.json").write_text(
    json.dumps(chapters, ensure_ascii=False, indent=2), encoding="utf-8"
)

slides = [
    (
        "FitTrack AI",
        "Body weight estimation from images and anthropometric data",
        [
            "IIT3241, topic 09",
            "[StudentName] / [StudentID]",
            "Engineering demonstration, 1 December 2026",
        ],
    ),
    (
        "A local workflow for adult fitness tracking",
        "Python connects image processing to a saved result",
        [
            "Photograph and waist measurement",
            "Measured or reference-calibrated height",
            "Estimated weight and BMI, with history",
        ],
    ),
    (
        "The browser captures, Python computes",
        "Flask, Jinja, MediaPipe Pose, scikit-learn and SQLite",
        [
            "Camera or upload: preview and annotate",
            "Vision: validate landmarks and extract shoulder ratio",
            "Regression: predict weight, calculate BMI, save on review",
        ],
    ),
    (
        "Image scale requires a reference",
        "Calibration uses four points confirmed by the user",
        [
            "Object top and bottom, crown and floor",
            "Height = body pixels / reference pixels × reference cm",
            "Coplanar object and straight camera reduce geometric error",
        ],
    ),
    (
        "The image feature enters the regression",
        "Shoulder width divided by apparent nose-to-foot span",
        [
            "Inputs: height cm, waist cm, shoulder ratio",
            "JSON metadata checks feature order, units and version",
            "Pose has no crown landmark. Calibration uses separate manual points",
        ],
    ),
    (
        "History preserves the result and its origin",
        "Photographs remain outside SQLite",
        [
            "Analyses: UUID, timestamp, measurements and estimates",
            "Profile: one current local record",
            "Plans: seven days, sample or AI source, profile snapshot",
        ],
    ),
    (
        "Synthetic evaluation checks the scripts",
        "No measured human accuracy result is available",
        [
            "80 synthetic rows, 40 synthetic IDs",
            "60 train rows, 20 test rows, zero participant overlap",
            "Synthetic MAE: measurements 1.909 kg, combined 1.628 kg",
            "Reference-height MAE: not run. Real weight MAE: not run",
        ],
    ),
    (
        "Optional features are secondary",
        "The assessed workflow is image-based weight estimation",
        [
            "Workout and meal pages are separate extras",
            "Sample plans are labelled and editable",
            "Online generation is not part of the evaluated result",
        ],
    ),
    (
        "Observed technical checks passed",
        "Evidence comes from backend and browser runs",
        [
            "12 backend test methods passed",
            "Browser upload, analysis, save and history passed",
            "Sample-plan editing and 390px layout checked",
            "Physical webcam and real-data MAE remain unverified",
        ],
    ),
    (
        "Demonstration and next steps",
        "Show a complete workflow and an invalid image",
        [
            "Capture or permitted upload, analyse, save, retrieve",
            "Blank image: explain missing landmarks",
            "Collect permitted real measurements and evaluate error",
            "Complete manual camera checks before claiming them",
        ],
    ),
]
sections = []
for index, (title, subtitle, items) in enumerate(slides, start=1):
    body = "\n".join(f"      <li>{html.escape(item)}</li>" for item in items)
    sections.append(
        f'  <section class="slide">\n'
        '    <div class="kicker">FITTRACK AI / IIT3241</div>\n'
        f"    <h1>{html.escape(title)}</h1>\n"
        f'    <p class="subtitle">{html.escape(subtitle)}</p>\n'
        f"    <ul>\n{body}\n    </ul>\n"
        f"    <footer>Topic 09 <span>{index} / {len(slides)}</span></footer>\n"
        "  </section>\n"
    )
deck = (
    """<!doctype html>
<html lang="en">
  <meta charset="utf-8" /><meta name="viewport" content="width=device-width" /><title>
    FitTrack AI presentation</title
  ><style>
    * {
      box-sizing: border-box;
    }
    body {
      margin: 0;
      background: #182e25;
      font-family: Arial;
      color: #1b342a;
    }
    .slide {
      background: #f5f6ee;
      min-height: 100vh;
      padding: 8vh 8vw;
      display: none;
      position: relative;
    }
    .slide.active {
      display: block;
    }
    .kicker {
      font-size: 15px;
      letter-spacing: 3px;
      color: #57734a;
    }
    h1 {
      font-size: 44px;
      line-height: 1.15;
      max-width: 1100px;
      margin: 45px 0 20px;
    }
    p.subtitle {
      font-size: 23px;
      color: #5c735c;
    }
    ul {
      padding-left: 25px;
      margin-top: 45px;
      max-width: 1100px;
    }
    li {
      font-size: 25px;
      line-height: 1.5;
      margin: 20px 0;
    }
    footer {
      position: absolute;
      bottom: 35px;
      left: 8vw;
      right: 8vw;
      font-size: 13px;
      color: #60725f;
    }
    footer span {
      float: right;
    }
    #controls {
      position: fixed;
      bottom: 10px;
      right: 15px;
      z-index: 10;
    }
    button {
      padding: 8px;
      background: #d5e8ae;
      border: 0;
      margin-left: 5px;
      cursor: pointer;
    }
    @media print {
      @page {
        size: 13.333in 7.5in;
        margin: 0;
      }
      .slide,
      .slide.active {
        display: block;
        width: 13.333in;
        height: 7.5in;
        min-height: 0;
        padding: 55px 75px;
        break-after: page;
      }
      h1 {
        font-size: 36px;
        margin-top: 30px;
      }
      li {
        font-size: 22px;
        margin: 17px 0;
      }
      p.subtitle {
        font-size: 21px;
      }
      footer {
        left: 75px;
        right: 75px;
      }
      #controls {
        display: none;
      }
    }
  </style>
"""
    + "".join(sections)
    + """  <div id="controls">
    <button onclick="go(-1)">←</button><button onclick="go(1)">→</button
    ><button onclick="document.documentElement.requestFullscreen()">Fullscreen</button>
  </div>
  <script>
    let n = 0;
    const s = [...document.querySelectorAll(".slide")];
    function go(d) {
      n = Math.max(0, Math.min(s.length - 1, n + d));
      s.forEach((x, i) => x.classList.toggle("active", i === n));
    }
    go(0);
    document.onkeydown = (e) => {
      if (["ArrowRight", "PageDown", " "].includes(e.key)) go(1);
      if (["ArrowLeft", "PageUp"].includes(e.key)) go(-1);
    };
  </script>
</html>
"""
)
(OUT / "slides.html").write_text(deck, encoding="utf-8")
print("Report and 10-slide offline HTML deck generated.")
