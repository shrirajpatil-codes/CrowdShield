# CrowdShield
### AI-Powered Crowd-Crush and Heat Risk Monitoring System

**CrowdShield** is a software-based crowd safety monitoring and early-warning platform designed to identify potential crowd-crush and heat-related risks at mass gatherings.

It combines computer vision, environmental data analysis and predictive analytics to help identify dangerous conditions and support timely preventive action.

## Problem Statement

Mass gatherings such as festivals, pilgrimages, concerts and public events can experience dangerous crowd congestion and heat-related emergencies.

Traditional crowd management approaches often respond after a dangerous situation has developed. CrowdShield aims to address this challenge through proactive monitoring and early-warning capabilities.

## Proposed Solution

CrowdShield integrates two major monitoring components:

- **Crush Monitoring:** Uses computer vision to detect people, estimate crowd counts and analyse zone-wise crowd density.
- **Heat Monitoring:** Analyses temperature and humidity data to identify potentially risky environmental conditions.

The platform combines these inputs through a risk analysis engine and provides alerts and recommended preventive actions through an interactive dashboard.

## Key Features

- AI-based person detection using YOLO.
- Crowd counting and zone-wise density estimation.
- Temperature and humidity monitoring using datasets.
- Combined crowd and heat risk analysis.
- Density trend analysis and predictive alerts.
- Green, Amber and Red risk classification.
- Interactive monitoring dashboard.
- Suggested preventive actions.

## Technology Stack

- Python
- YOLO
- OpenCV
- Streamlit
- Scikit-learn
- Pandas
- NumPy
- Plotly

## System Architecture

Data Input → Computer Vision and Environmental Analysis → Risk Assessment and Prediction → Dashboard and Alerts.

## Data Sources

The prototype uses publicly available crowd datasets and sample videos, along with historical or explicitly simulated environmental data.

Dataset sources and their respective licences will be documented as they are finalised.

## Installation

1. Clone the repository.
2. Create and activate a Python virtual environment.
3. Install the required dependencies.
4. Run the Streamlit application.

## Run Locally

```bash
pip install -r requirements.txt
streamlit run app.py
```

## Prototype Scope and Limitations

This version is a software-based working prototype. It uses public datasets, sample video inputs and software-based environmental data instead of physical CCTV installations or IoT hardware.

Crowd density estimates depend on camera perspective and zone calibration. Predictive outputs and risk classifications are prototype estimates and require further real-world validation.

## Future Scope

- Integration with live CCTV cameras.
- IoT-based environmental monitoring.
- Advanced Crowd Pressure Index.
- Pre-event crowd simulation.
- Evacuation route mapping.
- Mobile and SMS notifications.
- Deployment across multiple venues.

## Team

**Team ZeroThreat**

KIT's College of Engineering, Kolhapur

INC﻿URSION 2027