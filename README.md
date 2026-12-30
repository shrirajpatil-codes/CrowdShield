
# CrowdShield
### AI-Powered Crowd-Crush and Heat Risk Monitoring System

CrowdShield is a software-based crowd safety monitoring prototype designed to analyse crowd density and environmental heat conditions in public gathering areas.

It combines computer vision, environmental data analysis, a rule-based risk assessment engine, and an interactive dashboard to help identify potentially risky conditions across monitored zones.

The system processes uploaded video footage to detect people and estimate zone-wise crowd density. It also analyses temperature and humidity data, evaluates crowd and heat risks together, and displays the assessment through a Streamlit dashboard with risk classifications, alerts, and suggested preventive actions.

> **Project Status:** Working software prototype with four integrated modules.

---

## Table of Contents

- [Problem Statement](#problem-statement)
- [Our Solution](#our-solution)
- [Key Features](#key-features)
- [System Architecture](#system-architecture)
- [Project Modules](#project-modules)
- [Technology Stack](#technology-stack)
- [Data Sources and Inputs](#data-sources-and-inputs)
- [Risk Assessment Methodology](#risk-assessment-methodology)
- [Dashboard](#dashboard)
- [Project Structure](#project-structure)
- [Installation and Setup](#installation-and-setup)
- [Running CrowdShield](#running-crowdshield)
- [Running Tests](#running-tests)
- [Current Scope and Limitations](#current-scope-and-limitations)
- [Future Scope](#future-scope)
- [Team](#team)

---

## Problem Statement

Large public gatherings such as festivals, concerts, religious events, pilgrimages, and public celebrations can experience overcrowding and heat-related risks.

High crowd density, restricted movement, rising temperatures, and inadequate environmental monitoring can contribute to unsafe conditions.

Traditional crowd management methods may depend heavily on manual observation and may not always provide a combined view of crowd conditions and environmental factors.

There is a need for a system that can analyse available crowd and environmental data, identify potentially risky zones, and present useful information to support better monitoring and preventive decision-making.

## Our Solution

CrowdShield provides a software-based approach to crowd and heat risk monitoring.

The system works through four integrated modules:

1. **Crowd Detection:** Detects people in uploaded video footage and estimates crowd count and density for configured zones.
2. **Heat Monitoring:** Processes temperature and humidity information from CSV files, sample data, or historical weather data.
3. **Risk Assessment Engine:** Combines crowd and heat risk levels using configurable rule-based logic.
4. **Interactive Dashboard:** Presents the assessment through zone-wise information, charts, risk classifications, alerts, and recommended actions.

The objective is to provide a consolidated view of crowd and environmental conditions to support monitoring and preventive action.

---

## Key Features

### Crowd Detection and Density Estimation
- Person detection using the pre-trained YOLO11n model.
- Video-based crowd analysis using OpenCV and Ultralytics.
- Configurable monitoring zones.
- Zone-wise people counting.
- Crowd density calculation in people per square metre.
- Green, Amber, and Red crowd risk classification.
- Configurable video processing settings.

### Heat and Environmental Monitoring
- Temperature and relative humidity data processing.
- CSV-based environmental data input.
- Built-in synthetic sample data for demonstrations.
- Historical weather data retrieval through the Open-Meteo Historical Weather API.
- Heat Index calculation using the NOAA/NWS methodology where applicable.
- Data validation and quality checks.
- Detection of missing, invalid, duplicate, and stale readings.
- Zone-wise heat risk classification.

### Combined Risk Assessment
- Combines crowd and heat risk information.
- Zone-wise combined risk assessment.
- Configurable crowd and heat weights.
- Risk scoring and Green, Amber, and Red classifications.
- Handling of incomplete and outdated data.
- Risk factors and suggested preventive actions.
- Automatic generation of alerts for non-Green risk conditions.

### Interactive Dashboard
- Demonstration Data mode.
- Integrated Assessment mode.
- Video upload and processing.
- Heat data source selection.
- Zone-wise crowd and heat information.
- Overall and zone-wise risk summaries.
- Density trends and visual charts.
- Risk alerts and recommended actions.

---

## System Architecture

CrowdShield follows a modular architecture in which each module performs a specific task and passes its output to the next stage.

```text
                  INPUT DATA
                      |
          +-----------+-----------+
          |                       |
          v                       v
   UPLOADED VIDEO           HEAT DATA INPUT
          |                       |
          v                       v
    MODULE 1                MODULE 2
  Crowd Detection        Heat Monitoring
          |                       |
          v                       v
   People Count,           Temperature,
   Zone Density            Humidity,
                           Heat Index
          |                       |
          +-----------+-----------+
                      |
                      v
                  MODULE 3
                Risk Engine
                      |
                      v
             Combined Risk Analysis
                      |
                      v
                  MODULE 4
              Streamlit Dashboard
                      |
                      v
          Risk Levels, Alerts, Charts
          and Recommended Actions
```

### Processing Workflow

1. The user uploads a video and configures monitoring zones.
2. CrowdShield processes selected video frames and detects people.
3. The system calculates people count and density for each configured zone.
4. The user selects a heat data source and provides or retrieves environmental data.
5. The heat module validates the readings and calculates the Heat Index where applicable.
6. The risk engine matches crowd and heat information using zone identifiers and assessment timestamps.
7. The combined assessment is generated for each zone.
8. The dashboard displays the results, including risk levels, alerts, and suggested actions.

---

## Project Modules

### Module 1: Crowd Detection and Density Estimation

**Main files:** `crowd_detection.py`, `crowd_detection_demo.py`

This module analyses uploaded video footage to detect people and estimate crowd density in configured monitoring zones.

**How it works:**

- Loads the pre-trained YOLO11n object detection model through Ultralytics.
- Reads the uploaded video using OpenCV.
- Processes selected frames according to the configured frame interval.
- Detects people and draws bounding boxes around detected individuals.
- Uses the bottom-centre point of a person's bounding box to determine the zone to which the detection belongs.
- Counts people within each configured zone.
- Calculates crowd density using the zone's configured area.

**Crowd Density Formula:**

```text
Crowd Density = Number of People / Zone Area
```

The density is expressed in people per square metre (people/m²).

**Prototype Crowd Risk Classification:**

| Risk Level | Density |
|---|---|
| Green | Below 4 people/m² |
| Amber | 4 to below 5 people/m² |
| Red | 5 or more people/m² |

These are illustrative prototype thresholds and are not universally validated crowd-safety standards.

**Configurable video processing settings include:**

- Detection confidence threshold.
- Frame processing interval.
- Maximum video processing duration.
- Detection image size.
- Monitoring zone coordinates and area.

**Important:** The module performs frame-based person detection. It does not currently provide persistent tracking of individual people across video frames.

---

### Module 2: Heat Monitoring and Environmental Risk Analysis

**Main files:** `heat_analysis.py`, `heat_analysis_demo.py`

This module analyses environmental conditions using temperature and relative humidity information.

It helps identify potentially risky heat conditions in monitored zones.

**Supported input sources:**

1. **CSV Upload:** Users can upload environmental data containing timestamps, zone identifiers, temperature, and humidity.
2. **Synthetic Sample Data:** Built-in sample data is available for testing and demonstration.
3. **Open-Meteo Historical Weather API:** Retrieves historical weather reanalysis data for a selected location and period.

**Processing includes:**

- Reading and validating environmental data.
- Processing timestamps and zone identifiers.
- Checking missing and invalid values.
- Identifying duplicate readings.
- Checking humidity ranges and timestamp consistency.
- Identifying outdated readings.
- Calculating Heat Index where applicable.
- Classifying heat risk based on configured prototype thresholds.

**Heat Index:**

The module uses the NOAA/NWS Heat Index methodology where its applicability conditions are met.

Heat Index represents the combined effect of air temperature and relative humidity on how hot conditions feel.

**Important distinction:**

Heat Index is not the same as Wet Bulb Globe Temperature (WBGT).

CrowdShield does not calculate or infer WBGT from temperature and humidity alone. WBGT is available only when supplied separately as input.

**Data source limitations:**

Open-Meteo Historical Weather provides historical weather reanalysis information. It is not a live physical sensor feed and may not represent the exact indoor or zone-level conditions at an event venue.

---

### Module 3: Combined Crowd and Heat Risk Assessment Engine

**Main files:** `risk_engine.py`, `risk_engine_demo.py`, `sample_risk_data.py`, `test_risk_engine.py`

This module combines the outputs of Module 1 and Module 2 to assess the overall risk for each monitored zone.

Instead of analysing crowd density and heat conditions independently, the engine considers both factors together.

**Main processing steps:**

1. Receives crowd detection results and heat analysis results.
2. Matches the information using zone identifiers.
3. Selects the latest usable heat reading at or before the assessment timestamp.
4. Checks the validity and freshness of the available data.
5. Evaluates the individual crowd and heat risk levels.
6. Calculates a combined risk score.
7. Assigns a combined risk classification.
8. Generates risk factors, alerts, and suggested actions.

**Default Prototype Scoring Configuration:**

| Parameter | Default Value |
|---|---:|
| Crowd Weight | 0.6 |
| Heat Weight | 0.4 |
| Green Risk Points | 0 |
| Amber Risk Points | 50 |
| Red Risk Points | 100 |
| Both Elevated Bonus | 10 |
| Amber Minimum Score | 20 |
| Red Minimum Score | 60 |
| Maximum Heat Reading Age | 60 minutes |

**Combined Risk Score:**

```text
Combined Score =
(Crowd Weight × Crowd Risk Points)
+
(Heat Weight × Heat Risk Points)
```

When both crowd and heat risk are Amber or higher, an additional prototype bonus is applied.

The engine also ensures that the combined risk is not classified below the more severe of the two individual risk levels.

**Combined Risk Classification:**

| Risk Level | Combined Score |
|---|---|
| Green | Below 20 |
| Amber | 20 to below 60 |
| Red | 60 or above |

These scoring rules and thresholds are configurable prototype logic. They are not scientifically validated or official emergency safety standards.

**Handling Incomplete Data:**

- Missing or invalid information is not automatically treated as Green.
- Outdated heat readings are not used for scoring.
- If one risk component is unknown, the assessment is marked incomplete unless a known Amber or Red condition must be preserved.
- Data-quality issues are included in the assessment output.

**Recommended Actions:**

Depending on the identified risk, the engine can suggest actions such as:

- Monitoring the affected zone.
- Preparing to control entry.
- Reviewing entry flow and gate access.
- Checking water points, shade, and cooling arrangements.
- Keeping medical support ready.
- Verifying missing or invalid data.

These are informational recommendations. The current prototype does not automatically contact emergency services or event personnel.

---

### Module 4: Interactive Monitoring Dashboard

**Main files:** `app.py`, `dashboard_inputs.py`, `dashboard_integration.py`

The dashboard is developed using Streamlit and connects the three processing modules into a single interface.

It provides two operating modes.

#### 1. Demonstration Data Mode

This mode displays predefined demonstration data to help users understand the dashboard layout, risk classifications, charts, and alerts without processing a new video.

#### 2. Integrated Assessment Mode

This mode connects the actual outputs of the developed modules.

Users can:

- Upload a video file.
- Set the assessment date and time.
- Configure monitoring zones and their areas.
- Adjust video detection settings.
- Select a heat data source.
- Upload a heat data CSV, use synthetic sample data, or retrieve historical weather data.
- Run the integrated assessment.

**Dashboard displays:**

- Total people detected in the final processed frame.
- Number of monitored zones.
- Number of critical zones.
- Active risk alerts.
- Zone-wise people count.
- Zone area and crowd density.
- Temperature and relative humidity.
- Heat Index, where applicable.
- Crowd, heat, and combined risk classifications.
- Crowd density trends from available processed data.
- Risk factors and recommended actions.
- Data-quality information.

The dashboard also handles the conversion of video-relative timestamps into assessment timestamps using the date and time provided by the user.

**Important:** Demonstration Data mode uses predefined sample information. Integrated Assessment mode uses the outputs produced from the selected video and environmental data sources.

---

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Core programming language |
| YOLO11n | Pre-trained person detection model |
| Ultralytics | YOLO model loading and inference |
| OpenCV | Video reading and frame processing |
| Streamlit | Interactive dashboard |
| Pandas | Data processing and CSV handling |
| NumPy | Numerical operations |
| Plotly | Interactive charts and visualisations |
| Requests | HTTP requests for external weather data |
| ImageIO-FFmpeg | Video decoding support |

---

## Data Sources and Inputs

CrowdShield currently supports software-based inputs for demonstration and assessment.

| Input | Source | Purpose |
|---|---|---|
| Crowd Video | User-uploaded video | Person detection and density estimation |
| Heat Data | User-uploaded CSV | Environmental analysis |
| Sample Heat Data | Built-in synthetic data | Demonstration and testing |
| Historical Weather | Open-Meteo Historical Weather API | Historical temperature and humidity data |
| Zone Configuration | User-defined | Zone boundaries and area |

### Sample Heat Data

The repository includes `sample_heat_data.csv` for testing the environmental data processing workflow.

The built-in synthetic sample data is illustrative and must not be interpreted as actual measurements from a real event venue.

### Video Input

The system accepts video input for offline processing. Detection results depend on video quality, camera perspective, detection settings, and zone configuration.

---

## Dashboard

The CrowdShield dashboard provides a consolidated view of the assessment.

Its main purpose is to make the results of the four modules easier to understand through visual summaries and zone-wise information.

The dashboard includes:

- Overall risk summary.
- Zone-wise risk information.
- Crowd density visualisation.
- Environmental data table.
- Risk alerts.
- Recommended preventive actions.
- Data-quality information.

---

## Project Structure

The main project files are organised as follows:

```text
CrowdShield/
│
├── app.py
│
├── crowd_detection.py
├── crowd_detection_demo.py
│
├── heat_analysis.py
├── heat_analysis_demo.py
│
├── risk_engine.py
├── risk_engine_demo.py
├── sample_risk_data.py
│
├── dashboard_inputs.py
├── dashboard_integration.py
│
├── sample_heat_data.csv
│
├── test_risk_engine.py
├── test_dashboard_integration.py
│
├── requirements.txt
├── README.md
│
└── Other project files and supporting documentation
```

**Note:** This is a high-level view of the main project files, not an exhaustive listing of every file in the repository.

---

## Installation and Setup

Follow these steps to run CrowdShield on your local machine.

### Prerequisites

Install the following before starting:

- Python 3.11
- Git
- Visual Studio Code (recommended)
- Internet connection for installing dependencies and retrieving external weather data

### Step 1: Clone the Repository

Open PowerShell or the VS Code terminal and run:

```powershell
git clone https://github.com/shrirajpatil-codes/CrowdShield.git
```

### Step 2: Navigate to the Project Folder

```powershell
cd CrowdShield
```

### Step 3: Create a Virtual Environment

```powershell
python -m venv venv
```

### Step 4: Activate the Virtual Environment

For Windows PowerShell:

```powershell
.\venv\Scripts\Activate.ps1
```

If PowerShell blocks script execution, run:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

Then activate the environment again:

```powershell
.\venv\Scripts\Activate.ps1
```

### Step 5: Upgrade pip

```powershell
python -m pip install --upgrade pip
```

### Step 6: Install Dependencies

```powershell
pip install -r requirements.txt
```

This installs the required Python packages listed in `requirements.txt`.

The YOLO11n model weights are downloaded automatically by Ultralytics when required and when they are not already available locally.

---

## Running CrowdShield

After completing the installation steps, make sure the virtual environment is activated.

Run the following command from the project folder:

```powershell
streamlit run app.py
```

The application will start locally.

Open the URL displayed in the terminal. The default Streamlit address is:

```text
http://localhost:8501
```

You can now use the CrowdShield dashboard.

### Running the Project Again

When reopening the project, you do not need to repeat the installation process.

Open the project folder and run:

```powershell
.\venv\Scripts\Activate.ps1
```

Then:

```powershell
streamlit run app.py
```

### Updating the Repository

To get the latest changes from the main branch:

```powershell
git pull origin main
```

If the project dependencies have changed, install them again:

```powershell
pip install -r requirements.txt
```

---

## Running Tests

CrowdShield includes automated tests for the risk engine and dashboard integration.

To execute the complete test suite, run:

```powershell
python -m unittest discover -v
```

The tests cover areas such as:

- Crowd and heat risk assessment.
- Combined risk calculations.
- Green, Amber, and Red risk scenarios.
- Missing and invalid input handling.
- Stale heat reading handling.
- Risk alert generation.
- Dashboard integration.
- Timestamp conversion and data propagation.

The integrated project test suite has successfully completed **46 tests** in the development environment.

---

## Current Scope and Limitations

CrowdShield is currently a working software prototype. Its results are intended to demonstrate the developed processing and risk-assessment workflow.

The following limitations should be considered:

1. **Offline Video Processing:** The current implementation processes uploaded video files. Direct live CCTV streaming is not implemented.

2. **Detection Accuracy:** Person detection depends on camera angle, video resolution, lighting, visibility, crowd overlap, and model confidence settings.

3. **Zone Calibration:** Crowd density depends on correctly configured zone boundaries and area values. The configured area should represent the real monitored area for meaningful density estimates.

4. **No Persistent Person Tracking:** The current implementation detects people in processed frames but does not maintain individual identities across frames.

5. **Environmental Data:** Temperature and humidity values come from CSV files, synthetic samples, or historical weather reanalysis. Physical IoT sensor integration is not currently implemented.

6. **Historical Weather Limitations:** Regional historical weather data may not represent actual conditions inside a particular venue or individual monitoring zone.

7. **Heat Index and WBGT:** Heat Index is calculated where applicable. WBGT is not inferred from temperature and humidity alone.

8. **Prototype Risk Thresholds:** Crowd density bands, heat thresholds, risk weights, and combined scoring rules are illustrative and require validation against suitable real-world safety guidance and venue-specific conditions.

9. **No Validated Future Prediction:** The current system displays available density trends and performs rule-based risk assessment. It does not provide a scientifically validated prediction of future stampede or crowd-crush events.

10. **No Automatic Emergency Response:** Alerts and recommended actions are displayed on the dashboard. The system does not automatically send SMS, email, or emergency notifications to authorities.

11. **Demonstration Data:** Synthetic and predefined demonstration data must not be interpreted as actual measurements or proof that a real venue is safe.

CrowdShield is intended as a decision-support prototype and should not replace trained crowd-safety personnel, professional risk assessment, or established emergency management procedures.

---

## Future Scope

The following improvements can be explored in future versions:

- Integration with live CCTV camera feeds.
- IoT-based environmental sensors for real-time temperature and humidity monitoring.
- Improved crowd tracking and movement analysis.
- Advanced crowd pressure and movement indicators.
- Pre-event crowd simulation.
- Improved prediction and early-warning methods validated using real-world data.
- Evacuation route mapping and safer movement guidance.
- SMS, email, and mobile notifications.
- Multi-camera and multi-venue monitoring.
- Real-world testing and validation with event safety professionals.

These are proposed future enhancements and are not part of the current implemented prototype.

---

## Team

**Team ZeroThreat**

KIT's College of Engineering, Kolhapur

**INC﻿URSION 2027**

---

## Disclaimer

CrowdShield is an academic and software-development prototype created to demonstrate crowd detection, environmental data analysis, and combined risk assessment.

Its outputs are estimates based on the available inputs and configured prototype rules. They are not certified safety measurements, emergency predictions, or guarantees of venue safety.

Real-world deployment would require appropriate hardware integration, venue-specific calibration, extensive validation, and review by qualified crowd-safety professionals.

---
