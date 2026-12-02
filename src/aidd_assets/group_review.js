window.aiddGroupReview = function (runId, rec, group, api) {
    const firstRow = group.rows[0];
    const key = String(firstRow);
    let previous = (rec.reviews || {})[key] || '';
    let editVersion = 0;

    const details = document.createElement('details');
    const summary = document.createElement('summary');
    summary.textContent = '处理理由';

    const label = document.createElement('label');
    const labelText = document.createElement('span');
    labelText.textContent = '我的处理理由';
    const textarea = document.createElement('textarea');
    textarea.rows = 3;
    textarea.style.display = 'block';
    textarea.style.width = '100%';
    textarea.style.boxSizing = 'border-box';
    textarea.value = previous;
    textarea.addEventListener('input', function () {
        editVersion += 1;
    });
    label.append(labelText, textarea);

    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = '保存处理理由';
    const status = document.createElement('div');
    status.setAttribute('role', 'status');

    button.addEventListener('click', async function () {
        const text = textarea.value.trim();
        if (!text || Array.from(text).length > 1600) {
            status.textContent = '处理理由须为 1 至 1600 个字符。';
            textarea.focus();
            return;
        }

        const submittedVersion = editVersion;
        button.disabled = true;
        status.textContent = '正在保存…';
        try {
            const result = await api('review', { id: runId, group: firstRow, previous, text });
            if (!result || result.ok !== true || typeof result.text !== 'string') {
                throw new Error('保存失败，请重试。');
            }
            previous = result.text;
            rec.reviews = rec.reviews || {};
            rec.reviews[key] = previous;
            if (editVersion === submittedVersion) {
                textarea.value = previous;
                status.textContent = '处理理由已保存。';
            } else {
                status.textContent = '已保存提交的处理理由。当前编辑仍在草稿中。';
            }
        } catch (error) {
            const message = error && error.message ? error.message : '保存失败，请重试。';
            status.textContent = message + ' 当前草稿已保留。';
        } finally {
            button.disabled = false;
        }
    });

    details.append(summary, label, button, status);
    return details;
};
