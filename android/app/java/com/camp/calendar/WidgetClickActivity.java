package com.camp.calendar;

import android.app.Activity;
import android.content.Intent;
import android.os.Bundle;

/**
 * 小组件列表项点击中转: 带 event_id 的走编辑面板, 其余 (日期标题行/底部空白区) 进主页.
 * 自身透明无界面, 启动目标后立即结束.
 */
public class WidgetClickActivity extends Activity {
    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Intent from = getIntent();
        Intent target;
        if (from.hasExtra(CampWidgetProvider.EXTRA_EVENT_ID)) {
            target = new Intent(this, EditActivity.class);
            target.putExtra(CampWidgetProvider.EXTRA_EVENT_ID,
                    from.getIntExtra(CampWidgetProvider.EXTRA_EVENT_ID, -1));
        } else {
            target = new Intent(this, MainActivity.class);
        }
        target.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        startActivity(target);
        finish();
        overridePendingTransition(0, 0);
    }
}
