import csv
import os
from datetime import datetime


class ReportGenerator:

    def __init__(self):
        self.report_folder = "reports"

        os.makedirs(
            self.report_folder,
            exist_ok=True
        )

    def generate_report(self, events):

        timestamp = datetime.now().strftime(
            "%Y%m%d_%H%M%S_%f"
        )

        filename = f"exam_report_{timestamp}.csv"

        file_path = os.path.join(
            self.report_folder,
            filename
        )

        with open(
            file_path,
            "w",
            newline="",
            encoding="utf-8"
        ) as file:

            writer = csv.writer(file)

            writer.writerow([
                "Warning Number",
                "Event",
                "Duration (seconds)",
                "Time", "session_id", "event_id", "start_s", "end_s", "evidence",
                "priority", "explanation"
            ])

            for index, event in enumerate(
                events, start=1
            ):

                writer.writerow([
                    index,
                    event["event"],
                    event["duration"],
                    event["time"],
                    *(event.get(key) for key in ("session_id", "event_id", "start_s", "end_s",
                                                 "evidence", "priority", "explanation"))
                ])

        print("Report generated successfully")
        print("Report saved at:", file_path)

        return file_path
