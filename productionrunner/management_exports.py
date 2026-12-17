"""Download the same filtered management job totals in portable formats."""
import csv
import io
from xml.sax.saxutils import escape
from flask import Response

HEADERS=['Job','PN','Revision','Part type (current catalog)','Request source','Fulfillment','Source reference','Produced in period','Shipped in period','Shipped from stock in period','Still owed now','Cancelled','Period from','Period through','Timezone','Snapshot UTC']


def job_rows(config,data):
    return [[t['id'],t['pn'],t['revision'],t['part_type'],t['source'],t['fulfillment'],t['source_reference'] or '',t['produced'],t['shipped'],t['inventory'],t['remaining'],t['cancelled'],str(config['start']),str(config['through']),str(config['zone']),data['generated_at']] for t in data['jobs']]


def safe(value):
    if isinstance(value,str) and value.lstrip().startswith(('=','+','-','@')):
        return "'"+value
    return value


def export(config,data,organization,kind):
    rows=job_rows(config,data)
    metadata=[['Organization',organization],['Period from',str(config['start'])],['Period through',str(config['through'])],['Timezone',str(config['zone'])],['Snapshot UTC',data['generated_at']]]
    metadata += [[key.replace('_',' ').title(),value or 'All'] for key,value in config['filters'].items()]
    note='Produced and shipped are for the selected period. Still owed is the current balance. Part type uses the current catalog.'
    if kind=='csv':
        stream=io.StringIO();writer=csv.writer(stream);writer.writerow(HEADERS)
        writer.writerows([safe(v) for v in row] for row in rows)
        payload=stream.getvalue();mime='text/csv'
    elif kind=='xlsx':
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill, Alignment
        from openpyxl.utils import get_column_letter
        wb=Workbook();summary=wb.active;summary.title='Report details'
        for row in metadata:summary.append([safe(v) for v in row])
        summary.append(['Notes',note]);summary.column_dimensions['A'].width=24;summary.column_dimensions['B'].width=95
        summary.cell(summary.max_row,2).alignment=Alignment(wrap_text=True)
        summary.row_dimensions[summary.max_row].height=45
        ws=wb.create_sheet('Job totals');ws.append(HEADERS)
        for row in rows:ws.append([safe(v) for v in row])
        ws.freeze_panes='C2';ws.auto_filter.ref=ws.dimensions
        for cell in ws[1]:
            cell.font=Font(bold=True,color='FFFFFF');cell.fill=PatternFill('solid',fgColor='007C80');cell.alignment=Alignment(wrap_text=True)
        ws.row_dimensions[1].height=32
        for i in range(1,len(HEADERS)+1):ws.column_dimensions[get_column_letter(i)].width=32 if i in (2,7,16) else 23
        for row in ws.iter_rows(min_row=2,min_col=8,max_col=11):
            for cell in row:cell.number_format='#,##0'
        stream=io.BytesIO();wb.save(stream);payload=stream.getvalue()
        mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    else:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import landscape,A4
        from reportlab.lib.styles import getSampleStyleSheet,ParagraphStyle
        from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,LongTable,TableStyle
        stream=io.BytesIO();styles=getSampleStyleSheet()
        small=ParagraphStyle('ReportCell',parent=styles['Normal'],fontSize=8,leading=11,splitLongWords=True)
        para=lambda value:Paragraph(escape(str(value)),small)
        doc=SimpleDocTemplate(stream,pagesize=landscape(A4),rightMargin=30,leftMargin=30,topMargin=30,bottomMargin=35,title='Management job totals',author=organization)
        story=[Paragraph('Management job totals',styles['Title']),para(organization),Spacer(1,8)]
        story += [para(' | '.join(f'{key}: {value}' for key,value in metadata[1:5])),Spacer(1,6),para('Filters: '+ '; '.join(f'{key}: {value}' for key,value in metadata[5:])),Spacer(1,6),para(note),Spacer(1,12)]
        # Identity columns wrap; quantity columns remain wide enough for readable totals.
        headers=['Job / revision','Part / type','Source / reference','Fulfillment','Produced','Shipped','From stock','Still owed']
        table_rows=[[para(v) for v in headers]]
        for row in rows:
            values=[f'{row[0]} / {row[2]}',f'{row[1]} / {row[3]}',f'{row[4]} / {row[6]}',row[5]+(' (cancelled)' if row[11] else ''),*row[7:11]]
            table_rows.append([para(v) for v in values])
        if rows:
            table_rows.append([para(v) for v in ['Totals','','','',*[sum(row[i] for row in rows) for i in range(7,11)]]])
        else:story.append(para('No jobs match these filters.'))
        table=LongTable(table_rows,colWidths=[125,170,130,95,65,65,65,65],repeatRows=1,hAlign='LEFT')
        table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#DCEEF0')),('VALIGN',(0,0),(-1,-1),'TOP'),('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white,colors.HexColor('#F3F6F7')]),('BOTTOMPADDING',(0,0),(-1,-1),8),('TOPPADDING',(0,0),(-1,-1),8),('LINEBELOW',(0,0),(-1,0),1,colors.HexColor('#007C80'))]))
        story.append(table)
        def footer(canvas,document):
            canvas.saveState();canvas.setFont('Helvetica',8);canvas.drawString(30,18,'ProductionRunner | Management results');canvas.drawRightString(landscape(A4)[0]-30,18,f'Page {document.page}');canvas.restoreState()
        doc.build(story,onFirstPage=footer,onLaterPages=footer);payload=stream.getvalue();mime='application/pdf'
    return Response(payload,mimetype=mime,headers={'Content-Disposition':f'attachment; filename=management-results.{kind}','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})
