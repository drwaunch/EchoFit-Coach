# EchoFit Coach

EchoFit Coach is our wearable fitness coaching project. It combines a Raspberry Pi, an IMU, computer vision, speech input/output, LED feedback, and a desktop app to help analyze exercise form in real time. The goal of the project was to build a system that could act like a hands-free workout coach by giving users immediate feedback while they exercise.

This repository contains the code for the full EchoFit Coach system. It includes both the Raspberry Pi side of the project and the desktop application side. Together, these components allow the system to detect body movement, track reps, identify form issues, and provide live feedback through audio, LEDs, and the user interface.

At this stage, the system supports three exercises:

- squat
- deadlift
- sit-up

## What this repository contains

This repo includes the code for the main parts of the system:

### Raspberry Pi side
The Raspberry Pi acts as the wearable control system. It is responsible for:

- reading IMU data
- handling speech recognition and text-to-speech
- controlling the LED ring
- managing workout state and rep logic
- receiving keypoint data from the desktop app over TCP

### Desktop app side
The desktop application is responsible for:

- running the camera feed
- using the pose model to detect body keypoints
- extracting the keypoints needed for workout analysis
- sending those keypoints to the Raspberry Pi
- displaying workout information in the UI

## How the system works

The system is split between the desktop and the Raspberry Pi.

The desktop app runs the computer vision pipeline. It captures video from a camera, runs pose estimation, and sends important body keypoints to the Pi. The Raspberry Pi reads IMU data at the same time and combines that sensor data with the pose data from the desktop. Based on the selected workout, the Pi decides whether the user is performing the movement correctly and then sends feedback.

That feedback can appear in a few different ways:

- spoken coaching/audio feedback
- LED color changes
- live UI updates on the desktop app

This design let us separate the heavy vision processing from the hardware and feedback logic, which made the system easier to organize and test.

## Main features

- real-time rep tracking for squat, deadlift, and sit-up
- pose-based exercise analysis using a YOLO pose model
- IMU-based pitch/roll tracking for additional form and safety checks
- speech command support for hands-free interaction
- text-to-speech audio feedback
- LED ring feedback for fast visual cues
- desktop UI for exercise selection, live camera view, and workout status
- TCP communication between the desktop app and Raspberry Pi

## Main folders / files

### Raspberry Pi code
- `pi_main.py` – main entry point for the Pi
- `pi/` – main Pi subsystem code
- `pi/analysis/` – workout-specific analysis logic
- `pi/audio/` – speech input/output code
- `pi/imu/` – IMU processing logic
- `pi/led/` – LED ring control
- `pi/net/` – TCP/network communication
- `IMU.py` – low-level IMU interface

### Desktop app code
- `run_app.py` – launches the desktop app
- `ui_main.py` – main UI logic
- `cv_worker.py` – camera + pose processing worker
- `cv_keypoints.py` – converts pose results into usable keypoints
- `pi_client.py` – TCP client used to talk to the Pi
- `models/` – stored model files used by the app
- `assets/` – UI assets and related files

## Source of the code

Most of the code in this repository was developed as part of our EchoFit Coach project. A lot of the work involved integrating multiple subsystems together rather than building only one standalone algorithm.

The original parts of the repo mainly include:

- workout state/control logic
- rep counting and exercise analysis logic
- IMU integration
- TCP networking between the Pi and desktop
- speech interaction flow
- LED behavior logic
- desktop app UI flow
- full-system integration

The project also uses outside libraries, frameworks, and model files. Some examples include:

- Vosk for offline speech recognition
- YOLO pose model for keypoint detection
- OpenCV for camera/video handling
- PySide6 for the UI
- rpi_ws281x for LED control

So overall, this repo is a mix of our own project code and external libraries/models needed to make the system work.

## Design choices we made

One important design choice was splitting the system between the Raspberry Pi and the desktop app. We did this because the computer vision portion is more demanding, while the Pi was better suited for hardware interaction and wearable-side control. This made the system more practical and also helped with debugging.

Another design choice was to give feedback in more than one way. Instead of only showing results on a screen, the system also uses voice and LED feedback. That makes it easier for a person to use while actively working out, since they do not need to constantly look at the monitor.

We also chose to keep the exercise logic separated by workout type. Squats, deadlifts, and sit-ups all have different movement patterns, so it made more sense to give each one its own analyzer logic rather than forcing everything into one generic system.

## Future improvements

There are several improvements that could be made in the future:

- add more exercises
- improve pose/model robustness
- add more IMUs to other parts of the body
- make the wearable hardware smaller and cleaner
- improve the speech command system
- support more platforms more easily
- potentially move to stronger embedded hardware for on-device vision

## Overall

EchoFit Coach is a full-system wearable fitness coaching prototype that combines embedded sensing and computer vision into one project. This repository shows the full implementation of that system, including the Pi-side hardware/control logic and the desktop-side vision/UI logic. The project demonstrates real-time rep tracking, form analysis, and multi-modal feedback in a way that is meant to be practical during live exercise.
