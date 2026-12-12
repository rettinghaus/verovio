import argparse
import difflib
import filecmp
import json
from pathlib import Path
from urllib.parse import quote

import py_midicsv as pm
from diffimg import diff as pngdiff
from jsondiff import similarity as jsondiff
from lxml import etree
from PIL import Image, ImageChops, ImageOps

ns = {'svg': 'http://www.w3.org/2000/svg'}

linkToTestSuiteCat = 'https://www.verovio.org/test-suite.xhtml?cat='
linkToTestInEditor = 'https://editor.verovio.org/?file='
testSuiteRepo = 'rism-digital/verovio-test-suite'
w3cMusicXmlRepo = 'w3c-cg/musicxmlTestSuite'
gregorioRepo = 'gregorio-project/gregorio-test'

SOURCE_EXTENSIONS = ('.mei', '.musicxml', '.mxl', '.xml', '.gabc')

def start_webpage():
    html = etree.Element('html')
    head = etree.Element('head')
    html.append(head)
    title = etree.SubElement(head, 'title')
    title.text = 'Verovio test suite for Pull Request'

    etree.SubElement(head, 'link', attrib={
                     'rel': 'stylesheet', 'href': 'https://www.verovio.org/css/bootstrap/css/bootstrap.min.css', 'type': 'text/css'})
    etree.SubElement(head, 'link', attrib={
                     'rel': 'stylesheet', 'href': 'https://www.verovio.org/css/bootstrap/css/bootstrap-theme.min.css', 'type': 'text/css'})
    etree.SubElement(head, 'link', attrib={
                     'rel': 'stylesheet', 'href': 'https://www.verovio.org/css/verovio.css', 'type': ' text/css'})

    etree.SubElement(head, 'script', attrib={
                     'src': 'https://www.verovio.org/javascript/jquery.min.js', 'type': 'text/javascript'})
    etree.SubElement(head, 'script', attrib={
                     'src': 'https://www.verovio.org/javascript/bootstrap.min.js', 'type': 'text/javascript'})

    body = etree.Element('body')

    html.append(body)
    return html, body


def end_webpage(html, body, html_out_file: Path):
    js = """
    $(document).ready(function(){
        $(".nav-tabs a").click(function(e){
            e.preventDefault();
            $(this).tab('show');
        });
        $("a.before-after").click(function(e){
            e.preventDefault();
            $(this).parent().next('.img-before-after').toggle();
        });
    });
    """
    script = etree.SubElement(body, 'script', attrib={
                              'type': 'text/javascript'})
    script.text = js

    docType = '<!DOCTYPE html>'
    tree = etree.ElementTree(html)
    tree.write(str(html_out_file), xml_declaration=False,
               doctype=docType, method='html', pretty_print=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description='Examine differences in renderings of MEI scores')
    parser.add_argument('input_dir1', type=Path)
    parser.add_argument('input_dir2', type=Path)
    parser.add_argument('output_dir', type=Path)
    parser.add_argument('--test-suite-dir', type=Path, help='Test suite checkout for links to the input files')
    parser.add_argument('--w3c-musicxml-dir', type=Path, help='W3C MusicXML test suite checkout for input links')
    # parser.add_argument('--gabc-dir', type=Path, help='GABC test suite checkout for input links')
    parser.add_argument('-t', '--threshold', required=False, type=float,
                        default=0.001, help='Threshold for visual difference in percent')
    args = parser.parse_args()

    html, body = start_webpage()
    div = etree.Element('div', attrib={'class': 'container'})
    body.append(div)
    text1 = etree.SubElement(div, 'h3')
    text2 = etree.SubElement(div, 'p')
    ulTablist = etree.SubElement(
        div, 'ul', attrib={'class': 'nav nav-pills', 'role': 'tablist'})
    divTabcontent = etree.SubElement(
        div, 'div', attrib={'class': 'tab-content'})

    totalChanges = 0
    categoryChanges = 0
    log = []
    log_midi = []

    path_in1: Path = args.input_dir1
    path_in2: Path = args.input_dir2
    path_out: Path = args.output_dir

    for category in sorted(path_in1.iterdir()):
        item1 = category.name
        if item1.startswith('.') or not category.is_dir():
            continue

        out_cat_dir = path_out / item1
        out_cat_dir.mkdir(parents=True, exist_ok=True)

        if item1 == 'xmlFiles':
            repo, suite_dir = w3cMusicXmlRepo, args.w3c_musicxml_dir
        # elif item1 == 'gabcFiles':
        #     repo, suite_dir = gabcRepo, args.gabc_dir
        else:
            repo, suite_dir = testSuiteRepo, args.test_suite_dir

        source_rel_paths = {}
        if suite_dir and (suite_dir / item1).is_dir():
            cat_suite_dir = suite_dir / item1
            for ext in SOURCE_EXTENSIONS:
                for source in sorted(cat_suite_dir.rglob(f'*{ext}')):
                    rel_source = source.relative_to(cat_suite_dir)
                    if any(part.startswith('.') for part in rel_source.parts):
                        continue
                    rel_key = rel_source.with_suffix('').as_posix()
                    source_rel_paths[rel_key] = rel_source.as_posix()

        category_link = linkToTestSuiteCat + quote(item1)
        if item1.startswith('_') or repo != testSuiteRepo:
            category_link = f'https://github.com/{repo}/tree/main/{quote(item1)}'

        divTab = etree.SubElement(divTabcontent, 'div', attrib={
                                  'id': item1, 'class': 'tab-pane', 'role': 'tabpanel'})
        etree.SubElement(divTab, 'hr')
        h4 = etree.SubElement(divTab, 'h4')
        a = etree.SubElement(
            h4, 'a', attrib={'href': category_link, 'target': '_blank'})
        a.text = 'Open the test suite for this category'
        table = etree.SubElement(divTab, 'table', attrib={
                                 'class': 'table table-bordered'})

        nbChanges = 0

        for svgFile1 in sorted(category.iterdir()):
            # skip directories, hidden files, and non-SVG files
            if not svgFile1.is_file() or svgFile1.name.startswith('.') or svgFile1.suffix != '.svg':
                continue

            item2 = svgFile1.name
            svgFile2 = path_in2 / item1 / item2
            if not svgFile2.is_file():
                parser.error(f'Missing baseline for {item1}/{item2}. Regenerate the reference output with the current test suite.')

            # filenames (input SVG and output PNG)
            name = svgFile1.stem
            in2_cat_dir = path_in2 / item1

            pngFile1 = category / f'{name}.png'
            pngFile2 = in2_cat_dir / f'{name}.png'
            jsonFile1 = category / f'{name}.json'
            jsonFile2 = in2_cat_dir / f'{name}.json'
            midiFile1 = category / f'{name}.mid'
            midiFile2 = in2_cat_dir / f'{name}.mid'

            pngFileOut = out_cat_dir / f'{name}.png'
            pngFile1Out = out_cat_dir / f'{name}.after.png'
            pngFile2Out = out_cat_dir / f'{name}.before.png'
            print(f'Comparing {name}')

            if jsonFile1.is_file() and jsonFile2.is_file():
                with jsonFile1.open('r') as f1, jsonFile2.open('r') as f2:
                    timeMap1 = json.load(f1)
                    timeMap2 = json.load(f2)
                if jsondiff(timeMap1, timeMap2) != 1:
                    print(f'::warning title=changes in time map detected::{name} produced a different time map')

            if midiFile1.is_file() and midiFile2.is_file():
                if not filecmp.cmp(midiFile1, midiFile2, shallow=False):
                    print(f'::warning title=changes in MIDI detected::{name} produced a different MIDI file')
                    csv1 = pm.midi_to_csv(str(midiFile1))
                    csv2 = pm.midi_to_csv(str(midiFile2))
                    diff = difflib.unified_diff(csv1, csv2, fromfile=str(midiFile1), tofile=str(midiFile2), n=0)
                    diff_str = ''.join(diff)
                    log_midi.append(f'****** {item1}:\n{diff_str}')

            diffValue = pngdiff(str(pngFile1), str(pngFile2), delete_diff_file=True)
            if diffValue > (args.threshold / 100.0):
                print(f'::warning title=changes in rendering detected::{name} produced a different rendering')
                row = etree.SubElement(table, 'tr')
                col = etree.SubElement(row, 'td')
                p = etree.SubElement(col, 'p')
                p.text = f'{name} (diff:{diffValue}) - '
                source_name = source_names.get(name)
                if suite_dir is None and repo == testSuiteRepo and item1 not in (
                    '_midi', '_musicxml', '_gabc'
                ):
                    source_name = f'{name}.mei'
                if source_name:
                    source_path = quote(f'{item1}/{source_name}')
                    source_url = f'https://githubusercontent.com{repo}/main/{source_path}'
                    if source_name.endswith('.mxl'):
                        a = etree.SubElement(p, 'a', attrib={'href': source_url, 'target': '_blank'})
                        a.text = 'Download this MusicXML test'
                    else:
                        a = etree.SubElement(p, 'a', attrib={'href': linkToTestInEditor + source_url, 'target': '_blank'})
                        a.text = 'Open this test in the Verovio Editor'
                etree.SubElement(col, 'img', attrib={
                                 'src': f'{item1}/{name}.png', 'class': 'img-responsive'})
                # link to show before - after
                p = etree.SubElement(col, 'p')
                a = etree.SubElement(
                    p, 'a', attrib={'href': '#', 'class': 'before-after'})
                a.text = 'Show before / after'
                divBeforeAfter = etree.SubElement(
                    col, 'div', attrib={'class': 'img-before-after', 'style': 'display: none'})
                etree.SubElement(divBeforeAfter, 'img', attrib={
                                 'src': f'{item1}/{name}.before.png', 'class': 'img-responsive'})
                etree.SubElement(divBeforeAfter, 'img', attrib={
                                 'src': f'{item1}/{name}.after.png', 'class': 'img-responsive'})

                nbChanges += 1

                im1 = Image.open(pngFile1)
                im1.save(pngFile1Out)
                im2 = Image.open(pngFile2)
                im2.save(pngFile2Out)
                difference = ImageChops.difference(im1, im2)

                diffIm1 = ImageOps.fit(im2, difference.size)
                R, G, B, A = difference.split()
                mask = Image.new('L', diffIm1.size, 255)
                diffIm2 = Image.merge('RGBA', (mask, G, B, A))
                diffIm2.paste(diffIm1, (0, 0), diffIm1)
                diffIm2.save(pngFileOut)

            tree1 = etree.parse(svgFile1)
            root1 = tree1.getroot()

            tree2 = etree.parse(svgFile2)
            root2 = tree2.getroot()

            # remove all attributes
            for node in root1.xpath('//*[@*]'):
                node.attrib.clear()

            for e in root1.findall('./svg:desc', namespaces=ns):
                root1.remove(e)

            # remove //svg/desc (version will be different)
            for node in root2.xpath('//*[@*]'):
                node.attrib.clear()

            for e in root2.findall('./svg:desc', namespaces=ns):
                root2.remove(e)

            # unused for now
            diff = xmldiff(root1, root2)
            if (len(diff) > 0):
                print(f'Node diff: {len(diff)}')

        if (nbChanges > 0):
            li = etree.SubElement(ulTablist, 'li', attrib={
                                  'role': 'presentation'})
            link = etree.SubElement(li, 'a', attrib={
                                    'data-toggle': 'tab', 'role': 'tab', 'aria-controls': item1, 'href': '#' + item1})
            link.text = item1.capitalize() + ' '
            span = etree.SubElement(link, 'span', attrib={'class': 'badge'})
            span.text = str(nbChanges)

            log.append("****** {}: {} ******".format(item1, nbChanges))
            categoryChanges += 1
            totalChanges += nbChanges

    text1.text = 'Test suite visual regression test for PR'
    text2.text = '{} change(s) detected in {} test category(ies)'.format(
        totalChanges, categoryChanges)

    htmlFileOut = os.path.join(path_out, 'index.html')
    end_webpage(html, body, htmlFileOut)

    if (totalChanges > 0):
        logFileOut = os.path.join(path_out, 'log.md')
        with open(logFileOut, 'w') as f:
            f.write("\n%s\n" % text2.text)
            for item in log:
                f.write("%s\n" % item)

    if log_midi:
        logMidiFileOut = os.path.join(path_out, 'log_midi.md')
        with open(logMidiFileOut, 'w') as f:
            for item in log_midi:
                f.write("%s\n" % item)
