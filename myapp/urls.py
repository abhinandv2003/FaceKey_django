from django.urls import path

from myapp import views, django_video_stream

urlpatterns=[
    path('LoginScreen/',views.LoginScreen),
    path('Logout/',views.Logout),
    path('AdminHome/',views.AdminHome),
    path('TutorialVideos/',views.TutorialVideos),
    path('UpdateTutorialVideo/<id>/',views.UpdateTutorialVideo),
    path('DeleteTutorialVideo/<id>/',views.DeleteTutorialVideo),
    path('Caretakers/',views.Caretakers),
    path('AcceptCareTaker/<id>/',views.AcceptCareTaker),
    path('RejectCareTaker/<id>/',views.RejectCareTaker),
    path('AdminViewComplaints/',views.AdminViewComplaints),
    path('ReplyComplaint/<id>/',views.ReplyComplaint),
    path('AdminViewDoubts/',views.AdminViewDoubts),
    path('ReplyDoubts/<id>/',views.ReplyDoubts),
    path('AdminViewFeedbacks/',views.AdminViewFeedbacks),





    path('FlutterLogin/',views.FlutterLogin),
    path('CareTakerRegistration/',views.CareTakerRegistration),
    path('CaretakerViewTutotrial/',views.CaretakerViewTutotrial),
    path('ViewProfile/',views.ViewProfile),
    path('UpdateProfile/',views.UpdateProfile),
    path('AskDoubt/',views.AskDoubt),
    path('ViewDoubts/',views.ViewDoubts),
    path('SendComplaint/',views.SendComplaint),
    path('ViewComplaints/',views.ViewComplaints),
    path('SendFeedback/',views.SendFeedback),
    path('ViewUserFeedbacks/',views.ViewUserFeedbacks),
    path('UserChangePassword/',views.UserChangePassword),
    path('ManagePatients/',views.ManagePatients),
    path('UpdatePatients/',views.UpdatePatients),
    path('ViewPatients/',views.ViewPatients),
    path('DeletePatients/',views.DeletePatients),
    path('PatientRequestDetect/',views.PatientRequestDetect),
    path('ViewPatientRequest/',views.ViewPatientRequest),
    path('UpdatePatientRequest/',views.UpdatePatientRequest),
    path('PatientFrequentRequests/',views.PatientFrequentRequests),
    path('video_feed/', django_video_stream.video_feed, name='video_feed'),
    path('stop_stream/', django_video_stream.stop_stream, name='stop_stream'),
    path('release_now/', django_video_stream.release_now, name='release_now'),  # Optional

    path('TriggerSOS/',views.TriggerSOS),
    path('CheckSOS/',views.CheckSOS),
    path('AcknowledgeSOS/',views.AcknowledgeSOS),
    path('CheckSOSAck/',views.CheckSOSAck),

]


