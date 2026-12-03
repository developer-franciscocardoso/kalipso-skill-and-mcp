package com.gestisoft.kalipso.scannerprobe;

import android.app.Activity;
import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
import android.os.Build;
import android.os.Bundle;
import android.view.KeyEvent;
import android.widget.Button;
import android.widget.EditText;
import android.widget.LinearLayout;
import android.widget.TextView;
import java.io.File;
import java.io.FileOutputStream;
import java.nio.charset.StandardCharsets;

public final class MainActivity extends Activity {
    private EditText barcode;
    private EditText quantity;
    private TextView result;
    private final StringBuilder rows = new StringBuilder();
    private final BroadcastReceiver receiver = new BroadcastReceiver() {
        @Override public void onReceive(Context context, Intent intent) {
            String value = intent.getStringExtra(
                "com.symbol.datawedge.data_string");
            if (value == null) value = intent.getStringExtra("data");
            if (value != null) record(value);
        }
    };

    @Override public void onCreate(Bundle saved) {
        super.onCreate(saved);
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setPadding(24, 24, 24, 24);
        TextView title = new TextView(this);
        title.setText("Scanner delivery probe - test only");
        layout.addView(title);
        barcode = input(layout, "Barcode", "");
        quantity = input(layout, "Quantity", "1");
        result = new TextView(this);
        result.setContentDescription("Result");
        result.setText("Ready");
        layout.addView(result);
        button(layout, "Record", () -> record(barcode.getText().toString()));
        button(layout, "Export", this::export);
        button(layout, "Clear test records", this::clear);
        barcode.setOnEditorActionListener((view, action, event) -> {
            if (event != null && event.getAction() == KeyEvent.ACTION_UP)
                return true;
            record(barcode.getText().toString());
            return true;
        });
        setContentView(layout);
        IntentFilter filter = new IntentFilter(
            "com.gestisoft.kalipso.scannerprobe.SCAN");
        if (Build.VERSION.SDK_INT >= 33)
            registerReceiver(receiver, filter, Context.RECEIVER_EXPORTED);
        else registerReceiver(receiver, filter);
        barcode.requestFocus();
    }

    private EditText input(LinearLayout layout, String label, String value) {
        EditText field = new EditText(this);
        field.setContentDescription(label);
        field.setHint(label);
        field.setSingleLine(true);
        field.setText(value);
        layout.addView(field);
        return field;
    }

    private void button(LinearLayout layout, String label, Runnable action) {
        Button button = new Button(this);
        button.setText(label);
        button.setOnClickListener(view -> action.run());
        layout.addView(button);
    }

    private void record(String value) {
        rows.append(quoted(value)).append(';');
        rows.append(quoted(quantity.getText().toString())).append('\n');
        result.setText("Received: " + value);
        barcode.setText("");
    }

    private String quoted(String value) {
        return "\"" + value.replace("\"", "\"\"") + "\"";
    }

    private void clear() {
        rows.setLength(0);
        barcode.setText("");
        result.setText("Ready");
    }

    private void export() {
        File target = new File(getExternalFilesDir(null), "scans.csv");
        try (FileOutputStream stream = new FileOutputStream(target)) {
            stream.write(rows.toString().getBytes(StandardCharsets.UTF_8));
            result.setText("Exported");
        } catch (Exception error) {
            result.setText("Export failed: " + error.getMessage());
        }
    }

    @Override public void onDestroy() {
        unregisterReceiver(receiver);
        super.onDestroy();
    }
}
