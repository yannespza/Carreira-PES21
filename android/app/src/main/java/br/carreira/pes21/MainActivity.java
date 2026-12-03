package br.carreira.pes21;

import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;

/**
 * App de Carreira PES 21 no celular: abre o app que roda no PC (mesmo Wi-Fi) em tela cheia.
 * Na primeira vez pede o link mostrado em Sistema > Celular (ou abre direto pelo QR code).
 */
public class MainActivity extends Activity {
    private static final String VERDE = "#8CFF2E", FUNDO = "#050A07", TEXTO = "#ECF5EE", CINZA = "#8EA394";
    private SharedPreferences prefs;
    private WebView web;
    private ValueCallback<Uri[]> arquivos;
    private boolean erro = false;

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        getWindow().setStatusBarColor(Color.parseColor(FUNDO));
        getWindow().setNavigationBarColor(Color.parseColor(FUNDO));
        prefs = getSharedPreferences("carreira", MODE_PRIVATE);
        guardarLink(getIntent());
        abrir();
    }

    @Override
    protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        if (guardarLink(intent)) abrir();
    }

    private boolean guardarLink(Intent intent) {
        Uri u = intent != null ? intent.getData() : null;
        if (u == null || !"http".equals(u.getScheme())) return false;
        prefs.edit().putString("url", u.toString()).apply();
        return true;
    }

    private void abrir() {
        String url = prefs.getString("url", null);
        if (url == null) telaLink(null);
        else telaWeb(url);
    }

    private static String normalizar(String s) {
        s = s.trim();
        if (s.isEmpty()) return null;
        if (!s.startsWith("http://") && !s.startsWith("https://")) s = "http://" + s;
        if (!s.matches("https?://[^/]+:\\d+.*")) {
            int i = s.indexOf('/', s.indexOf("//") + 2);
            s = i < 0 ? s + ":8775" : s.substring(0, i) + ":8775" + s.substring(i);
        }
        return s;
    }

    private void telaLink(String aviso) {
        LinearLayout l = new LinearLayout(this);
        l.setOrientation(LinearLayout.VERTICAL);
        l.setGravity(Gravity.CENTER_VERTICAL);
        l.setPadding(56, 56, 56, 56);
        l.setBackgroundColor(Color.parseColor(FUNDO));
        TextView t = new TextView(this);
        t.setText("Carreira PES 21");
        t.setTextColor(Color.parseColor(VERDE));
        t.setTextSize(28);
        t.setTypeface(null, android.graphics.Typeface.BOLD);
        l.addView(t);
        TextView d = new TextView(this);
        d.setText((aviso != null ? aviso + "\n\n" : "") +
                "No PC, abra o App de Carreira > Sistema > Celular e ligue o acesso.\n\n" +
                "Depois aponte a câmera do celular para o código (escolha abrir com \"Carreira PES 21\") " +
                "ou cole aqui o link que aparece embaixo do código.");
        d.setTextColor(Color.parseColor(CINZA));
        d.setTextSize(15);
        d.setPadding(0, 24, 0, 24);
        l.addView(d);
        final EditText e = new EditText(this);
        e.setHint("http://192.168.0.10:8775/?k=...");
        e.setInputType(InputType.TYPE_TEXT_VARIATION_URI);
        e.setTextColor(Color.parseColor(TEXTO));
        e.setHintTextColor(Color.parseColor("#5F7366"));
        String atual = prefs.getString("url", null);
        if (atual != null) e.setText(atual);
        l.addView(e);
        Button ok = new Button(this);
        ok.setText("Conectar");
        ok.setBackgroundColor(Color.parseColor(VERDE));
        ok.setTextColor(Color.parseColor("#071300"));
        LinearLayout.LayoutParams lp = new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT);
        lp.topMargin = 32;
        ok.setLayoutParams(lp);
        ok.setOnClickListener(v -> {
            String u = normalizar(e.getText().toString());
            if (u == null) return;
            prefs.edit().putString("url", u).apply();
            telaWeb(u);
        });
        l.addView(ok);
        web = null;
        setContentView(l);
    }

    private void telaWeb(String url) {
        web = new WebView(this);
        web.setBackgroundColor(Color.parseColor(FUNDO));
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setDatabaseEnabled(true);
        s.setLoadWithOverviewMode(true);
        s.setUseWideViewPort(true);
        s.setMediaPlaybackRequiresUserGesture(false);
        CookieManager.getInstance().setAcceptCookie(true);
        CookieManager.getInstance().setAcceptThirdPartyCookies(web, true);
        web.setWebViewClient(new WebViewClient() {
            @Override
            public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                String u = r.getUrl().toString();
                if (u.startsWith("carreira://tentar")) { erro = false; v.loadUrl(prefs.getString("url", url)); return true; }
                if (u.startsWith("carreira://link")) { telaLink(null); return true; }
                String base = Uri.parse(prefs.getString("url", url)).getHost();
                if (base != null && base.equals(r.getUrl().getHost())) return false;
                startActivity(new Intent(Intent.ACTION_VIEW, r.getUrl()));      // links de fora: navegador
                return true;
            }

            @Override
            public void onReceivedError(WebView v, WebResourceRequest r, WebResourceError err) {
                if (!r.isForMainFrame()) return;
                erro = true;
                v.loadDataWithBaseURL(null, paginaErro(), "text/html", "utf-8", null);
            }
        });
        web.setWebChromeClient(new WebChromeClient() {
            @Override
            public boolean onShowFileChooser(WebView v, ValueCallback<Uri[]> cb, FileChooserParams p) {
                if (arquivos != null) arquivos.onReceiveValue(null);
                arquivos = cb;
                try {
                    startActivityForResult(p.createIntent(), 7);
                } catch (Exception ex) {
                    arquivos = null;
                    return false;
                }
                return true;
            }
        });
        setContentView(web);
        web.loadUrl(url);
    }

    private String paginaErro() {
        return "<html><head><meta name='viewport' content='width=device-width, initial-scale=1'></head>" +
                "<body style='margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;" +
                "background:" + FUNDO + ";color:" + TEXTO + ";font-family:sans-serif;text-align:center;padding:24px'><div>" +
                "<h2>O PC não respondeu</h2><p style='color:" + CINZA + "'>O app conversa com o App de Carreira aberto no PC. " +
                "Confira se o PC está ligado com o app aberto e se o celular está no mesmo Wi-Fi.</p>" +
                "<p><a href='carreira://tentar' style='display:inline-block;background:" + VERDE + ";color:#071300;" +
                "padding:12px 20px;border-radius:10px;text-decoration:none;font-weight:bold'>Tentar de novo</a></p>" +
                "<p><a href='carreira://link' style='color:" + VERDE + "'>Trocar o endereço do PC</a></p></div></body></html>";
    }

    @Override
    protected void onActivityResult(int req, int res, Intent data) {
        super.onActivityResult(req, res, data);
        if (req == 7 && arquivos != null) {
            arquivos.onReceiveValue(WebChromeClient.FileChooserParams.parseResult(res, data));
            arquivos = null;
        }
    }

    @Override
    public void onBackPressed() {
        if (web != null && !erro && web.canGoBack()) web.goBack();
        else super.onBackPressed();
    }

    @Override
    protected void onResume() {
        super.onResume();
        if (web != null && erro) { erro = false; web.loadUrl(prefs.getString("url", "")); }
    }
}
