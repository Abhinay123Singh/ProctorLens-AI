import csv
from pathlib import Path
from datetime import datetime


EXTRA = ("session_id", "event_id", "start_s", "end_s", "evidence", "priority", "explanation")


class EventTimeline:

    def __init__(self):

        self.events = []

        self.reports_dir = (
            Path(__file__).parent / "reports"
        )

        self.reports_dir.mkdir(exist_ok=True)

    # Read exam report
    def load_exam_report(self, file_path):

        with open(
            file_path,
            "r",
            encoding="utf-8-sig"
        ) as file:

            reader = csv.DictReader(file)

            for row in reader:

                self.events.append({
                    **{key: row.get(key, "") for key in EXTRA},
                    "time": row["Time"],
                    "event": row["Event"],
                    "category": "Face/Gaze",
                    "duration": row["Duration (seconds)"],
                    "confidence": "",
                    "source": "Exam Monitor"
                })

        print("Exam report loaded successfully")

    # Read phone report
    def load_phone_report(self, file_path):

        with open(
            file_path,
            "r",
            encoding="utf-8-sig"
        ) as file:

            reader = csv.DictReader(file)

            for row in reader:

                confidence = float(
                    row["confidence"]
                ) * 100

                self.events.append({
                    **{key: row.get(key, "") for key in EXTRA},
                    "time": row["time"],
                    "event": row["event"],
                    "category": "Object Detection",
                    "duration": row.get("duration", ""),
                    "raw_confidence": row["confidence"],
                    "confidence": f"{confidence:.0f}%",
                    "source": "YOLO"
                })

        print("Phone report loaded successfully")

    # Sort events by time
    def sort_events(self):

        if all(row.get("start_s") for row in self.events):
            self.events.sort(key=lambda row: float(row["start_s"]))
            return
        self.events.sort(
            key=lambda event: datetime.strptime(
                event["time"],
                "%H:%M:%S"
            )
        )

    # Display all events
    def display_timeline(self):

        self.sort_events()

        print("\n----- UNIFIED EVENT TIMELINE -----")

        for index, event in enumerate(
            self.events, start=1
        ):

            print(
                f"{index}. "
                f"{event['time']} | "
                f"{event['event']} | "
                f"Duration: {event['duration'] or 'N/A'} | "
                f"Confidence: {event['confidence'] or 'N/A'}"
            )

        print("\nTotal Events:", len(self.events))

    # Generate combined CSV report
    def generate_report(self):

        self.sort_events()

        timestamp = datetime.now().strftime(
            "%Y%m%d_%H%M%S_%f"
        )

        file_path = (
            self.reports_dir
            / f"unified_timeline_{timestamp}.csv"
        )

        with open(
            file_path,
            "w",
            newline="",
            encoding="utf-8"
        ) as file:

            writer = csv.DictWriter(
                file,
                fieldnames=[
                    "time",
                    "event",
                    "category",
                    "duration",
                    "confidence",
                    "source", "raw_confidence", *EXTRA
                ]
            )

            writer.writeheader()
            writer.writerows(self.events)

        print("\nUnified report generated successfully")
        print("Report saved at:", file_path)

        return file_path
