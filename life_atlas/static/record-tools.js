'use strict';

$('#edit-dialog').addEventListener('close', event => {
  if (!event.target.open) event.target.removeAttribute('aria-labelledby');
});

const manualRecordTypes = ['event', 'person', 'place', 'trip', 'chapter'];

function openCreateMenu() {
  const dialog = $('#edit-dialog');
  $('#edit-content').innerHTML = `<h2 id="create-heading">Create a record</h2>
    <div class="dialog-actions" style="flex-wrap:wrap;justify-content:flex-start">
      ${manualRecordTypes.map(kind => `<button type="button" data-create-kind="${kind}">Add ${kind}</button>`).join('')}
    </div>`;
  dialog.setAttribute('aria-labelledby', 'create-heading');
  dialog.showModal();
  dialog.querySelector('[data-create-kind]').focus();
  dialog.querySelector('.dialog-actions').onclick = event => {
    const kind = event.target.closest('[data-create-kind]')?.dataset.createKind;
    if (!kind) return;
    dialog.close();
    if (kind === 'event') {
      if (view === 'diary' && selectedDay) $('#event-form').elements.start_date.value = selectedDay;
      $('#event-dialog').showModal();
    } else openManualRecord(kind);
  };
}

async function openManualRecord(kind, id) {
  const dialog = $('#edit-dialog');
  let record = {};
  if (id) {
    try {
      const response = await fetch(`api/detail/${kind}/${id}`);
      const detail = await response.json();
      if (!response.ok) throw new Error(detail.error || 'Could not open the record.');
      record = detail.item;
      record.aliases = (detail.aliases || []).map(alias => alias.alias).join('\n');
    } catch (error) {
      toast(error.message);
      return;
    }
    if (dialog.open) return;
  }
  const input = (name, label, attrs = '') => `<label>${label}<input name="${name}" value="${esc(record[name])}" ${attrs}></label>`;
  const notes = (name, label) => `<label>${label}<textarea name="${name}" rows="3" maxlength="16000">${esc(record[name])}</textarea></label>`;
  const dates = `<div class="grid2">${input('start_date', 'Start date', kind === 'chapter' ? 'type="date" required' : 'type="date"')}
    ${input('end_date', 'End date', 'type="date"')}</div>`;
  const status = ['confirmed', 'booked', 'planned', 'cancelled', 'resold', 'uncertain'];
  const fields = {
    person: () => input('relationship', 'Relationship', 'maxlength="100"') + notes('aliases', 'Aliases, one per line'),
    place: () => input('city', 'City') + input('region', 'Region') + input('country', 'Country')
      + input('latitude', 'Latitude', 'type="number" min="-90" max="90" step="any"')
      + input('longitude', 'Longitude', 'type="number" min="-180" max="180" step="any"'),
    trip: () => dates + `<label>Attendance<select name="status">${status.map(value =>
      `<option ${value === (record.status || 'planned') ? 'selected' : ''}>${value}</option>`).join('')}</select></label>`,
    chapter: () => dates,
  };
  const titled = kind === 'trip' || kind === 'chapter';
  $('#edit-content').innerHTML = `<h2 id="record-heading">${id ? 'Edit' : 'Add'} ${kind}</h2>
    <form>${input(titled ? 'title' : 'name', titled ? 'Title' : 'Name', 'required maxlength="250"')}
      ${fields[kind]()} ${kind === 'chapter' ? notes('summary', 'Summary') : notes('notes', 'Notes')}
      <p role="alert" hidden></p><button class="primary" type="submit">Save ${kind}</button></form>`;
  dialog.setAttribute('aria-labelledby', 'record-heading');
  const form = dialog.querySelector('form');
  form.onsubmit = async event => {
    event.preventDefault();
    const submit = form.querySelector('[type="submit"]');
    if (submit.disabled) return;
    submit.disabled = true;
    try {
      const response = await fetch('api/records', {method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({...Object.fromEntries(new FormData(form)), kind, id})});
      const saved = await response.json();
      if (!response.ok) throw new Error(saved.error || 'Could not save the record.');
      dialog.close();
      await load();
      await openEntity(kind, saved.id);
    } catch (error) {
      const feedback = form.querySelector('[role="alert"]');
      feedback.textContent = error.message;
      feedback.hidden = false;
    } finally {
      submit.disabled = false;
    }
  };
  dialog.showModal();
}

function manualMetadataFields() {
  return `<label>Add tags<input name="tags" placeholder="Separate tags with commas"></label>
    <details><summary>Add evidence</summary>
      <label>Evidence notes<textarea name="evidence_excerpt" rows="3" maxlength="8000"></textarea></label>
      <label>Source name<input name="evidence_source" maxlength="250"></label>
      <label>Source reference<input name="evidence_reference" maxlength="2048"></label>
      <label>Observed date<input name="evidence_date" type="date"></label>
    </details>`;
}

$('#event-form').querySelector('[type="submit"]').insertAdjacentHTML('beforebegin', manualMetadataFields());
