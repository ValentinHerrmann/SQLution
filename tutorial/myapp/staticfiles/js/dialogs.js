// Shared helper to create and manage modal dialogs
function createModal(config) {
  return new Promise((resolve) => {
    // Clean up any stale modals
    document.querySelectorAll('.modal-overlay').forEach(m => m.remove());
    
    const modalId = config.modalId;
    const modalHtml = `
      <div id="${modalId}" class="modal-overlay" style="
          position: fixed; top: 0; left: 0; width: 100%; height: 100%; 
          background: rgba(0,0,0,0.5); z-index: 9999; 
          display: flex; justify-content: center; align-items: center;">
          <div class="modal-content" style="
            background: white; padding: 20px; border-radius: 8px; 
            max-width: 400px; text-align: center; box-shadow: 0 4px 6px rgba(0,0,0,0.1); 
            background-color: var(--bg-tertiary); pointer-events: auto;">
            <div style="margin-bottom: 15px;">
              <i class="${config.iconClass}" style="font-size: 48px; color: ${config.color};"></i>
            </div>
            <p style="margin-bottom: 20px; font-size: 16px; color: var(--text-primary);">${config.message}</p>
            <div>
              ${config.buttons}
            </div>
          </div>
        </div>
    `;
    
    document.body.insertAdjacentHTML('beforeend', modalHtml);
    
    const modal = document.getElementById(modalId);
    const modalContent = modal.querySelector('.modal-content');
    let resolved = false;
    
    // the placeholder dialog (getValue) has no time limit: filling in several fields can take a while
    const safetyTimeout = config.getValue ? null : setTimeout(() => {
      if (!resolved) closeModal(config.field ? null : false);
    }, 60000);
    
    const closeModal = (result) => {
      if (resolved) return;
      resolved = true;
      clearTimeout(safetyTimeout);
      modal?.remove();
      resolve(result);
    };
    
    // Prevent clicks on modal content from bubbling
    if (modalContent) {
      modalContent.addEventListener('click', (e) => e.stopPropagation());
    }
    
    // The value of 'Ok': config.getValue() if given (several fields), else the value of the field
    const okValue = () => (config.getValue ? config.getValue() : config.field.value);

    // Attach button handlers ('Ok' of a dialog with a field returns its value)
    config.handlers.forEach(handler => {
      const btn = document.getElementById(handler.id);
      btn.addEventListener('click', (e) => {
        e.preventDefault();
        e.stopPropagation();
        closeModal(handler.result === true && config.field ? okValue() : handler.result);
      });
    });
    
    // Optional text input or dropdown below the message (see showInputDialog, showSelectDialog)
    if (config.field) {
      modalContent.querySelector('p').after(config.field);
      config.field.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') closeModal(okValue());
      });
      (config.field.querySelector('input, select') || config.field).focus();
    }
    
    // Handle clicking outside modal (a dialog with a field returns null, like 'Abbrechen')
    modal.addEventListener('click', (e) => {
      if (e.target === modal) closeModal(config.field ? null : false);
    });
  });
}

// Custom confirmation dialog with icon
function showConfirmDialog(message, iconClass = 'fas fa-exclamation-triangle', color = "var(--accent-warning)") {
  const timestamp = Date.now();
  const modalId = 'customConfirmModal_' + timestamp;
  const yesId = modalId + '_yes';
  const noId = modalId + '_no';
  
  return createModal({
    modalId: modalId,
    message: message,
    iconClass: iconClass,
    color: color,
    buttons: `
      <button id="${yesId}" class="btn btn-danger" style="margin-right: 10px; pointer-events: auto;">Weiter</button>
      <button id="${noId}" class="btn btn-primary" style="pointer-events: auto;">Abbrechen</button>
    `,
    handlers: [
      { id: yesId, result: true },
      { id: noId, result: false }
    ]
  });
}

function showAlertDialog(message, iconClass = 'fas fa-exclamation-triangle', color = "var(--accent-warning)") {
  const modalId = 'customAlertModal_' + Date.now();
  const okId = 'alertOk_' + Date.now();
  
  return createModal({
    modalId: modalId,
    message: message,
    iconClass: iconClass,
    color: color,
    buttons: `<button id="${okId}" class="btn btn-primary" style="margin-right: 10px; pointer-events: auto;">Ok</button>`,
    handlers: [
      { id: okId, result: true }
    ]
  });
}

// Dialog with a text input or a dropdown: resolves to its value, or null for 'Abbrechen'
function showFieldDialog(message, field, iconClass, color) {
  const modalId = 'customFieldModal_' + Date.now();
  const okId = modalId + '_ok';
  const cancelId = modalId + '_cancel';
  field.className = 'form-control';
  field.style.marginBottom = '20px';

  return createModal({
    modalId: modalId,
    message: message,
    iconClass: iconClass,
    color: color,
    field: field,
    buttons: `
      <button id="${okId}" class="btn btn-primary" style="margin-right: 10px; pointer-events: auto;">Ok</button>
      <button id="${cancelId}" class="btn btn-secondary" style="pointer-events: auto;">Abbrechen</button>
    `,
    handlers: [
      { id: okId, result: true },
      { id: cancelId, result: null }
    ]
  });
}

// Custom replacement for prompt(): resolves to the entered text, or null for 'Abbrechen'
function showInputDialog(message, value = '', iconClass = 'fas fa-edit', color = "var(--accent-warning)") {
  const input = document.createElement('input');
  input.type = 'text';
  input.value = value;
  return showFieldDialog(message, input, iconClass, color);
}

// Dialog with a dropdown: options are [{value, label}], resolves to the chosen value, or null for 'Abbrechen'
function showSelectDialog(message, options, selected = '', iconClass = 'fas fa-folder-open', color = "var(--accent-warning)") {
  const select = document.createElement('select');
  for (const option of options) {
    select.add(new Option(option.label, option.value, false, option.value === selected));
  }
  return showFieldDialog(message, select, iconClass, color);
}

// Dialog for the placeholders of a query: a text input per input name, a dropdown per dropdown
// ([{name, options: [{value, label}]}]). Resolves to {name: value}, or null for 'Abbrechen'
function showPlaceholderDialog(inputs, dropdowns) {
  const container = document.createElement('div');
  container.style.textAlign = 'left';
  container.style.marginBottom = '20px';
  const controls = {};
  const addControl = (name, control) => {
    const label = document.createElement('label');
    label.textContent = name;
    label.style.display = 'block';
    control.className = 'form-control';
    control.style.marginBottom = '10px';
    container.append(label, control);
    controls[name] = control;
  };
  for (const name of inputs) {
    const input = document.createElement('input');
    input.type = 'text';
    addControl(name, input);
  }
  for (const dropdown of dropdowns) {
    const select = document.createElement('select');
    for (const option of dropdown.options) {
      select.add(new Option(option.label, option.value));
    }
    addControl(dropdown.name, select);
  }
  const getValue = () => Object.fromEntries(Object.entries(controls).map(([name, control]) => [name, control.value]));

  const modalId = 'customPlaceholderModal_' + Date.now();
  const okId = modalId + '_ok';
  const cancelId = modalId + '_cancel';
  return createModal({
    modalId: modalId,
    message: 'Bitte Werte für die Platzhalter eingeben:',
    iconClass: 'fas fa-edit',
    color: 'var(--accent-warning)',
    field: container,
    getValue: getValue,
    buttons: `
      <button id="${okId}" class="btn btn-primary" style="margin-right: 10px; pointer-events: auto;">Ok</button>
      <button id="${cancelId}" class="btn btn-secondary" style="pointer-events: auto;">Abbrechen</button>
    `,
    handlers: [
      { id: okId, result: true },
      { id: cancelId, result: null }
    ]
  });
}

// Make dialogs globally accessible
globalThis.showConfirmDialog = showConfirmDialog;
globalThis.showAlertDialog = showAlertDialog;
globalThis.showInputDialog = showInputDialog;
globalThis.showSelectDialog = showSelectDialog;
globalThis.showPlaceholderDialog = showPlaceholderDialog;
