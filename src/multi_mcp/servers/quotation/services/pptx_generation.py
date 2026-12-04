from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.util import Emu, Inches
from datetime import date


HERE = Path(__file__).resolve().parent

TEMPLATE_PATH = HERE / "quotation_template.pptx"   # put your template next to this file

# Charts go on slide 7, one below the other, in this order.
# They are read from the request's own folder (see multi_mcp/workdir.py), saved by chart_generator.py
CHART_SLIDE = 7
CHART_FILES = [
    "Solar_Radiation_(kWh - m2- day).jpg",   # 1st (top)
    "Solar_AC_Energy_in_kWh.jpg",            # 2nd
    "M-O-M Generation Analysis.jpg",         # 3rd (bottom)
]
# free area on the slide, in inches - adjust to your template's title / footer
CHART_TOP, CHART_BOTTOM, CHART_SIDE, CHART_GAP = 2.2, 0.4, 0.6, 0.19


def replace_in_text_frame(text_frame, information):
    """
    Replace {{placeholder}} values while preserving
    the formatting of the existing PowerPoint text.
    """

    for paragraph in text_frame.paragraphs:

        # Keep checking because there may be multiple
        # placeholders in the same paragraph.
        while True:

            runs = paragraph.runs

            if not runs:
                break

            full_text = "".join(
                run.text or "" for run in runs
            )

            found_placeholder = False

            for key, value in information.items():

                placeholder = "{{" + key + "}}"

                start_index = full_text.find(placeholder)

                if start_index == -1:
                    continue

                end_index = start_index + len(placeholder)

                # -----------------------------------------
                # Find starting and ending runs
                # -----------------------------------------

                char_count = 0

                start_run_index = None
                end_run_index = None

                start_offset = None
                end_offset = None

                for i, run in enumerate(runs):

                    text = run.text or ""

                    run_start = char_count
                    run_end = char_count + len(text)

                    # Starting run
                    if (
                        start_run_index is None
                        and run_start <= start_index < run_end
                    ):
                        start_run_index = i
                        start_offset = start_index - run_start

                    # Ending run
                    if (
                        run_start < end_index <= run_end
                    ):
                        end_run_index = i
                        end_offset = end_index - run_start
                        break

                    char_count = run_end

                # Couldn't locate runs
                if (
                    start_run_index is None
                    or end_run_index is None
                ):
                    continue

                replacement = "" if value is None else str(value)

                # -----------------------------------------
                # Placeholder is inside ONE run
                # -----------------------------------------

                if start_run_index == end_run_index:

                    run = runs[start_run_index]

                    original_text = run.text or ""

                    run.text = (
                        original_text[:start_offset]
                        + replacement
                        + original_text[end_offset:]
                    )

                # -----------------------------------------
                # Placeholder spans MULTIPLE runs
                # -----------------------------------------

                else:

                    start_run = runs[start_run_index]
                    end_run = runs[end_run_index]

                    start_text = start_run.text or ""
                    end_text = end_run.text or ""

                    # Keep everything before placeholder
                    before_placeholder = start_text[:start_offset]

                    # Keep everything after placeholder
                    after_placeholder = end_text[end_offset:]

                    # Put replacement in the FIRST run.
                    # Therefore it inherits the formatting
                    # of the first placeholder run.
                    start_run.text = (
                        before_placeholder
                        + replacement
                    )

                    # Preserve text after placeholder
                    end_run.text = after_placeholder

                    # Remove only the runs between
                    # first and last placeholder runs.
                    for i in range(
                        start_run_index + 1,
                        end_run_index
                    ):
                        runs[i].text = ""

                found_placeholder = True
                break

            if not found_placeholder:
                break


def process_shape(shape, information):
    """
    Process:
    - normal text boxes
    - tables
    - grouped shapes
    """

    # -----------------------------------------
    # GROUP
    # -----------------------------------------

    if shape.shape_type == MSO_SHAPE_TYPE.GROUP:

        for child_shape in shape.shapes:
            process_shape(
                child_shape,
                information
            )

        return

    # -----------------------------------------
    # TEXT BOX / NORMAL SHAPE
    # -----------------------------------------

    if shape.has_text_frame:

        replace_in_text_frame(
            shape.text_frame,
            information
        )

    # -----------------------------------------
    # TABLE
    # -----------------------------------------

    if shape.has_table:

        for row in shape.table.rows:

            for cell in row.cells:

                replace_in_text_frame(
                    cell.text_frame,
                    information
                )


def add_charts(prs, chart_dir):
    """Position three charts vertically, matching the reference layout."""

    if len(prs.slides) < CHART_SLIDE:
        return

    slide = prs.slides[CHART_SLIDE - 1]

    charts = []

    for name in CHART_FILES:
        file = Path(chart_dir) / name

        if file.is_file():
            with Image.open(file) as img:
                charts.append((file, img.height / img.width))

    if not charts:
        return

    # -----------------------------------------
    # CHART AREA
    # -----------------------------------------

    slide_width = prs.slide_width
    slide_height = prs.slide_height

    left = int(slide_width * CHART_LEFT)
    area_w = int(slide_width * CHART_WIDTH)

    top = int(slide_height * CHART_TOP)
    area_h = int(
        slide_height * (1 - CHART_TOP - CHART_BOTTOM)
    )

    gap = int(slide_height * CHART_GAP)

    # -----------------------------------------
    # CALCULATE TOTAL CHART HEIGHT
    # -----------------------------------------

    stack_h = (
        sum(area_w * ratio for _, ratio in charts)
        + gap * (len(charts) - 1)
    )

    # Shrink charts proportionally if required
    scale = min(1, area_h / stack_h)

    width = int(area_w * scale)

    # Center charts horizontally
    chart_left = left + (area_w - width) // 2

    # -----------------------------------------
    # INSERT CHARTS
    # -----------------------------------------

    current_top = top

    for file, ratio in charts:

        height = int(width * ratio)

        slide.shapes.add_picture(
            str(file),
            Emu(chart_left),
            Emu(current_top),
            width=Emu(width),
            height=Emu(height)
        )

        current_top += height + gap


def pptx_generator(information, folder):
    """
    Generate the final quotation PPTX from the predefined template.
    Charts are read from, and the PPTX is saved into, the request's own folder.
    """

    if not Path(TEMPLATE_PATH).is_file():
        raise FileNotFoundError(f"Quotation template not found: {TEMPLATE_PATH}")

    prs = Presentation(str(TEMPLATE_PATH))

    for slide in prs.slides:

        for shape in slide.shapes:

            process_shape(
                shape,
                information
            )

    add_charts(prs, folder)

    output_path = Path(folder) / "quotation.pptx"
    prs.save(str(output_path))

    return str(output_path)


if __name__ == "__main__":
    # quick test: python pptx_generation.py   (needs quotation_template.pptx next to this file)
    test_information = {
        "proposal_capacity": "3.1",
        "name": "TEST CUSTOMER",
        "consumer_no": "123456789012",
        "date": date.today().strftime("%d/%m/%Y"),
    }
    print(pptx_generator(test_information, HERE))
