function copyToClipboard(text) {
    navigator.clipboard.writeText(text).then(function() {
        var popup = document.getElementById('copy-popup');
        popup.style.display = 'block';

        setTimeout(function() {
            popup.style.display = 'none';
        }, 2000);
    });
}

function enableButton() {
    document.getElementById('submitButton').disabled = false;
}

document.addEventListener('DOMContentLoaded', (event) => {
    var recaptcha = document.querySelector('.g-recaptcha');
    if (recaptcha) {
        recaptcha.setAttribute('data-theme', 'dark');
        recaptcha.setAttribute('data-callback', 'enableButton');
    }
});