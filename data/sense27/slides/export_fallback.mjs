import { mkdtemp, rename, rm, writeFile } from 'node:fs/promises';
import { createRequire } from 'node:module';
import { basename, dirname, join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

// Use the renderer and PDF library shipped together with the Codex Node runtime.
const runtime = createRequire(resolve(dirname(process.execPath), '../package.json'));
const { FileBlob, PresentationFile } = await import(pathToFileURL(runtime.resolve('@oai/artifact-tool')));
const { PDFDocument, PDFName, PDFString } = runtime('pdf-lib');
const source = fileURLToPath(new URL('../docs/SENSE-27_일본에어컨_ABS공급판단_8분발표.pptx', import.meta.url));
const pdfName = basename(source, '.pptx') + '.pdf';
const notesName = '발표자_노트_8분.md';
const emuPerPoint = 12700;

function addSourceLinks(pdf, page, elements) {
  for (const { hyperlink, bbox } of elements) {
    if (!hyperlink?.isExternal) continue;
    const left = bbox.xEmu / emuPerPoint;
    const top = page.getHeight() - bbox.yEmu / emuPerPoint;
    const rect = [left, top - bbox.heightEmu / emuPerPoint, left + bbox.widthEmu / emuPerPoint, top];
    const annotation = pdf.context.obj({
      Type: 'Annot', Subtype: 'Link', Rect: rect, Border: [0, 0, 0],
      A: { S: PDFName.of('URI'), URI: PDFString.of(hyperlink.uri) },
    });
    page.node.addAnnot(pdf.context.register(annotation));
  }
}

const deck = await PresentationFile.importPptx(await FileBlob.load(source));
const slides = deck.slides.items;
const metadata = deck.toProto().slides;
const pdf = await PDFDocument.create();
pdf.setTitle(basename(source, '.pptx'));
const notes = ['# 발표자 노트 · 8분'];

for (const [index, slide] of slides.entries()) {
  const { widthEmu, heightEmu, elements } = metadata[index];
  const png = await deck.export({ slide, format: 'png', scale: 2 });
  const picture = await pdf.embedPng(await png.arrayBuffer());
  if (picture.width < 1920 || picture.width * 9 !== picture.height * 16) {
    throw new Error(`${index + 1}장의 렌더링 크기를 확인하세요.`);
  }
  const page = pdf.addPage([widthEmu / emuPerPoint, heightEmu / emuPerPoint]);
  page.drawImage(picture, { x: 0, y: 0, width: page.getWidth(), height: page.getHeight() });
  addSourceLinks(pdf, page, elements);
  const body = slide.speakerNotes.text;
  if (!body) throw new Error(`${index + 1}장의 발표자 노트가 비어 있어요.`);
  notes.push(`## ${index + 1}장\n\n${body}`);
}

const outputDir = dirname(source);
const stage = await mkdtemp(join(outputDir, '.export-'));
try {
  await writeFile(join(stage, pdfName), await pdf.save());
  await writeFile(join(stage, notesName), notes.join('\n\n') + '\n', 'utf8');
  for (const name of [pdfName, notesName]) {
    await rename(join(stage, name), join(outputDir, name));
  }
} finally {
  await rm(stage, { recursive: true, force: true });
}
console.log(`PDF ${pdf.getPageCount()}쪽 · 발표자 노트 ${slides.length}장`);
