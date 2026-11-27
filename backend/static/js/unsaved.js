// Forms marked [data-unsaved-form]: changed fields mark their row, a [data-unsaved-count] line says how many
// changes are unsaved, and leaving the page with unsaved changes asks first. Submitting the form clears it.
// Another form marked [data-unsaved-other="Verb"] asks before its submit drops those changes.
(function () {
  var forms = document.querySelectorAll('[data-unsaved-form]');
  if (!forms.length) return;
  var submitting = false;
  function changed(field) {
    if (field.tagName === 'SELECT' && !field.multiple) {
      // Nothing marked selected in the page means the first option ("Choose…") is the saved value.
      var saved = [].find.call(field.options, function (o) { return o.defaultSelected; }) || field.options[0];
      return !!saved && !saved.selected;
    }
    if (field.tagName === 'SELECT') return [].some.call(field.options, function (o) { return o.selected !== o.defaultSelected; });
    if (field.type === 'checkbox' || field.type === 'radio') return field.checked !== field.defaultChecked;
    return field.value !== field.defaultValue;
  }
  function count(form) {
    var n = 0;
    form.querySelectorAll('select, input:not([type=hidden]), textarea').forEach(function (f) {
      if (f.form !== form) return;  // a field that belongs to another form (form="…") is not this form's change
      var dirty = changed(f);
      var row = f.closest('.list-group-item, tr');
      if (row) row.classList.toggle('is-changed', dirty);
      if (dirty) n++;
    });
    var out = form.querySelector('[data-unsaved-count]');
    if (out) out.textContent = n ? n + ' unsaved change' + (n === 1 ? '' : 's') : '';
    return n;
  }
  forms.forEach(function (form) { form.addEventListener('change', function () { count(form); }); });
  document.addEventListener('submit', function (e) {
    if (e.defaultPrevented) return;  // the form's own confirm was cancelled; the page stays
    var verb = e.target.getAttribute('data-unsaved-other');
    if (verb) {
      var n = [].reduce.call(forms, function (sum, f) { return sum + count(f); }, 0);
      if (n && !confirm(n + ' unsaved change' + (n === 1 ? '' : 's') + ' will be lost. ' + verb + ' anyway?')) {
        e.preventDefault();
        return;
      }
      submitting = true;  // the user agreed to drop them
    } else if (e.target.hasAttribute('data-unsaved-form')) {
      var otherDirty = e.target.hasAttribute('data-unsaved-peers') && [].some.call(forms, function (form) {
        return form !== e.target && count(form) > 0;
      });
      if (otherDirty && !confirm('Unsaved changes in the other form will be lost. Continue?')) {
        e.preventDefault();
        return;
      }
      submitting = true;  // saving the changes themselves
    }
    // Any other form (search, sign out, role switch, a picker's Show) leaves the page: beforeunload asks first.
  });
  window.addEventListener('beforeunload', function (e) {
    if (submitting) return;
    var dirty = [].some.call(forms, function (f) { return count(f) > 0; });
    if (dirty) { e.preventDefault(); e.returnValue = ''; }
  });
})();
