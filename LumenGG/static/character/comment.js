$(document).ready(function () {
    const lumenText = window.lumenLanguageText || {};
    const msg = (key, fallback) => lumenText[key] || fallback;

    function showStatus(text, isError) {
        const el = $('#코멘트상태');
        if (el.length) {
            el.text(text).toggleClass('is-error', !!isError).toggleClass('is-ok', !isError);
        } else {
            alert(text);
        }
    }

    $('#코멘트작성').submit(function () {
        const $form = $(this);
        const charId = $('#id_character').val();
        const $submit = $form.find('button[type="submit"]');
        $submit.prop('disabled', true);

        $.ajax({
            data: $form.serialize(),
            type: $form.attr('method'),
            url: $form.attr('action'),
            success: function (response) {
                if (response == '성공') {
                    showStatus(msg('commentSaved', '코멘트가 저장되어 그래프와 목록에 즉시 반영되었습니다.'), false);
                    if (typeof window.reloadCurrentCharacter === 'function') {
                        window.reloadCurrentCharacter(charId);
                    }
                } else {
                    showStatus(msg('commentFailed', '코멘트 작성에 실패했습니다. 반복된다면 운영자에게 문의 바랍니다.'), true);
                }
            },
            error: function () {
                showStatus(msg('commentFailed', '코멘트 작성에 실패했습니다. 반복된다면 운영자에게 문의 바랍니다.'), true);
            },
            complete: function () {
                $submit.prop('disabled', false);
            },
        });
        return false;
    });

    $('#코멘트삭제').click(function () {
        const deleteUrl = $('.v2-character-page').data('delete-comment-url');
        const charId = $('#id_character').val();
        const csrfToken = $('#코멘트작성 input[name="csrfmiddlewaretoken"]').val();
        if (!deleteUrl || !charId || !csrfToken) {
            return;
        }
        if (!window.confirm(msg('commentDeleteConfirm', '내 코멘트를 삭제할까요?'))) {
            return;
        }
        const $btn = $(this);
        $btn.prop('disabled', true);
        $.ajax({
            type: 'POST',
            url: deleteUrl,
            data: {
                character: charId,
                csrfmiddlewaretoken: csrfToken,
            },
            success: function (response) {
                if (response && response.ok) {
                    showStatus(msg('commentDeleted', '내 코멘트를 삭제했습니다.'), false);
                    if (typeof window.reloadCurrentCharacter === 'function') {
                        window.reloadCurrentCharacter(charId);
                    }
                } else {
                    showStatus(msg('commentFailed', '코멘트 처리에 실패했습니다. 다시 시도해 주세요.'), true);
                }
            },
            error: function () {
                showStatus(msg('commentFailed', '코멘트 처리에 실패했습니다. 다시 시도해 주세요.'), true);
            },
            complete: function () {
                $btn.prop('disabled', false);
            },
        });
    });
});
